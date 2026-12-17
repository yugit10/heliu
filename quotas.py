"""Read-only account metadata. Only return quota windows and balance amounts to the UI."""
import json
import shutil
import subprocess
import tempfile
import threading
import sqlite3
from contextlib import closing
import time
import urllib.request
import urllib.error
import os
import re
from datetime import datetime

import providers


def codex():
    exe = shutil.which("codex")
    if not exe:
        raise ValueError("未安装 Codex")
    with tempfile.TemporaryDirectory() as folder:
        proc = subprocess.Popen([exe, "app-server", "--listen", "stdio://"], cwd=folder,
            env=providers.cli_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, creationflags=providers.HIDDEN)

        def request(msg):
            proc.stdin.write((json.dumps(msg) + "\n").encode())
            proc.stdin.flush()
            if "id" in msg:
                for line in proc.stdout:
                    obj = json.loads(line)
                    if obj.get("id") == msg["id"]:
                        return obj["result"]
                raise RuntimeError

        timer = threading.Timer(26, proc.stdin.close)
        timer.start()
        try:
            request(dict(id=1, method="initialize", params=dict(clientInfo=dict(name="heliu", version="2.2.0"))))
            request(dict(method="initialized"))
            result = request(dict(id=2, method="account/rateLimits/read", params={}))
            record = result["rateLimits"]
            windows = []
            for key in ("primary", "secondary"):
                item = record.get(key)
                if item and item.get("usedPercent") is not None:
                    minutes = item.get("windowDurationMins")
                    label = {10080:"每周", 300:"5 小时", 1440:"每天"}.get(minutes, f"{minutes} 分钟" if minutes else "当前")
                    windows.append(dict(label=label, left=max(0,100-item["usedPercent"]), reset=item.get("resetsAt")))
            if not windows:
                raise RuntimeError
            return dict(windows=windows, available=result.get("ordinaryUsageAllowed") is not False and
                        all(w["left"]>0 for w in windows))
        finally:
            timer.cancel()
            proc.stdin.close()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                providers.terminate(proc)
            proc.stdout.close()


def deepseek():
    secret = providers.secret()
    if not secret:
        return dict(error="待配置密钥")
    req = urllib.request.Request("https://api.deepseek.com/user/balance",
                                headers={"Authorization":"Bearer " + secret})
    try:
        with urllib.request.build_opener(providers.NoRedirect()).open(req, timeout=15) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        return dict(error="密钥未通过验证" if exc.code in (401,403) else f"查询失败 HTTP {exc.code}")
    balances = [{k:entry[k] for k in ("total_balance","currency","granted_balance","topped_up_balance")}
                for entry in data["balance_infos"]]
    if not balances:
        raise RuntimeError
    return dict(balances=balances, available=bool(data["is_available"]))


def google():
    exe = providers.agy_path()
    if not exe:
        return dict(error="未安装反重力 CLI")
    raw = subprocess.run([exe,"usage","--json"],capture_output=True,encoding="utf8",errors="replace",
                         timeout=30,check=True,env=providers.cli_env(),cwd=providers.DATA,creationflags=providers.HIDDEN)
    return google_windows(json.loads(raw.stdout)["response"])


def google_windows(message):
    windows, extra = [], []
    for line in message.splitlines():
        match = re.search(r"(?<![-\d.])(\d+(?:\.\d+)?)\s*%", line)
        if not match or float(match[1])>100 or "remaining" not in line.lower():
            continue
        prefix=line[:match.start()].lower()
        label = "每周" if "weekly" in prefix else "5 小时" if re.search(r"\b(?:five|5)[ -]*(?:hours?|hrs?|h)\b",prefix) else "当前"
        reset = None
        try:
            reset = datetime.fromisoformat(line.split("\t")[-1].strip()).timestamp()
        except ValueError:
            pass
        item = dict(label=label, left=float(match[1]), reset=reset)
        if "gemini" in prefix:
            windows.append(item)
        if "claude" in prefix:
            item=dict(item,shared="gpt" in prefix)
            extra.append(item)
    if not windows and not extra:
        raise RuntimeError
    return dict(windows=windows, claude=extra, available=all(w["left"]>0 for w in windows) if windows else None)


class Quotas:
    def __init__(self):
        self.data = {}
        self.dirty = set()
        self.fetchers = dict(codex=codex, agy=google, deepseek=deepseek)
        self.locks = {name:threading.Lock() for name in self.fetchers}

    def invalidate(self, name):
        self.dirty.add("agy" if name=="claude" else name)

    def read(self, name):
        with self.locks[name]:
            previous = self.data.get(name, {})
            if name not in self.dirty and time.time() - previous.get("checked",0) < 10:
                return previous
            try:
                self.dirty.discard(name)
                item = self.fetchers[name]()
            except Exception:
                item = dict(error="查询失败，请检查网络或登录")
            item["checked"] = time.time()
            self.data[name] = item
            return item

    def options(self):
        options = providers.catalog()
        for name,item in self.data.copy().items():
            if time.time() - item["checked"] > 300:
                continue
            if item.get("windows"):
                options[name]["remaining"]=min(w["left"] for w in item["windows"])
            if item.get("claude"):
                options["claude"]["remaining"]=min(w["left"] for w in item["claude"])
            for b in item.get("balances",[]):
                if b.get("currency")=="CNY":
                    options[name]["balance"]=float(b["total_balance"])
            if item.get("available") is False or item.get("error") == "密钥未通过验证":
                options[name]["ready"] = False
            if any(w["left"]<=0 for w in item.get("claude", [])):
                options["claude"]["ready"] = False
        return options


class QuotaHistory:
    """One successful daily reading per local subscription window, no account identifiers."""
    def __init__(self,path):
        self.path=path
        with closing(sqlite3.connect(path)) as db,db:
            db.execute("""CREATE TABLE IF NOT EXISTS quota_history(
                day TEXT, provider TEXT, label TEXT, checked REAL, remaining REAL,
                PRIMARY KEY(day,provider,label))""")
            db.execute("DELETE FROM quota_history WHERE day < date('now','localtime','-6 days')")

    def record(self,provider,item):
        if provider not in ("codex","agy") or item.get("error") or not item.get("checked"):
            return
        values={}
        groups={provider:item.get("windows",[])}
        if provider=="agy":groups["claude"]=item.get("claude",[])
        for group,windows in groups.items():
            for window in windows:
                label,left=window["label"],window["left"]
                if group=="claude" and window.get("shared"):label="Claude/GPT · "+label
                key=(group,label)
                if type(left) in (float,int) and 0<=left<=100:
                    values[key]=min(values.get(key,100),left)
        if not values:return
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("DELETE FROM quota_history WHERE day < date('now','localtime','-6 days')")
            db.executemany("""INSERT INTO quota_history VALUES(date(?,'unixepoch','localtime'),?,?,?,?)
                ON CONFLICT(day,provider,label) DO UPDATE SET checked=excluded.checked,
                remaining=excluded.remaining WHERE excluded.checked>quota_history.checked""",
                [(item["checked"],group,k,item["checked"],v) for (group,k),v in values.items()])

    def week(self):
        with closing(sqlite3.connect(self.path)) as db:
            return [dict(day=d,provider=p,label=w,checked=t,left=v) for d,p,w,t,v in db.execute(
                """SELECT * FROM quota_history WHERE day BETWEEN date('now','localtime','-6 days')
                   AND date('now','localtime') ORDER BY provider,label,day""")]
