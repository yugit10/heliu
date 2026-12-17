import json
import sqlite3
import threading
import time
import uuid
import agy_usage
import providers
from budget import Ledger
from discussion import consider, verdict
from contextlib import closing
from copy import deepcopy

from workflow import packed_prompt, new_steps
from contextpack import describe,overflow
from routing import allocate


class Engine:
    """Serialize state transitions. Never hold the lock during inference."""

    def __init__(self, path, invoke):
        self.path = path
        self.ledger = Ledger(path)
        self.suggest = lambda run: None
        self.on_call = lambda provider: None
        self.invoke = invoke
        self.lock = threading.RLock()
        self.stops = {}
        self.pending_windows=set()
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, body TEXT)")
            for rid, body in db.execute("SELECT id,body FROM runs").fetchall():
                run = json.loads(body)
                if run["status"] == "running":
                    self._stop(run, "上次服务中断，可继续未完成的步骤。")
                    self.save(run)

    def save(self, run):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR REPLACE INTO runs VALUES (?,?)",
                       (run["id"], json.dumps(run, ensure_ascii=False)))

    def reporter(self,rid,key,stamp,extra=False):
        """Bound activity writes and reject late events from a previous attempt."""
        seen=set()
        def report(note,approach=None):
            if note in seen or len(seen)>=12:return
            seen.add(note)
            try:
                with self.lock:
                    r=self.get(rid)
                    step=r["steps"][key]
                    if extra:step=step["extras"][-1]
                    if r["status"]!="running" or step.get("started")!=stamp or step["status"]!="running":return
                    if approach and r.get("dev") and key!="plan":step["approach"]=approach
                    step.setdefault("activity",[]).append(dict(time=time.time(),note=note[:180]))
                    r["activityRevision"]=r.get("activityRevision",0)+1
                    self.save(r)
            except (KeyError,IndexError,sqlite3.Error):pass
        return report

    def get(self, rid):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT body FROM runs WHERE id=?", (rid,)).fetchone()
        if not row:
            raise KeyError("任务不存在")
        return json.loads(row[0])

    def history(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("""SELECT id,substr(json_extract(body,'$.goal'),1,64),
                json_extract(body,'$.status'),json_extract(body,'$.created'),
                CASE WHEN json_type(body,'$.dev')='object' THEN
                  CASE WHEN json_extract(body,'$.status')='done' AND json_extract(body,'$.dev.state') IN ('draft','applying','undoing') THEN 'review' END
                ELSE (SELECT json_extract(value,'$.status') FROM json_each(body,'$.steps')
                 WHERE json_extract(value,'$.status') IN ('failed','waiting') LIMIT 1) END,json_extract(body,'$.project'),
                json_extract(body,'$.pinned'),json_extract(body,'$.archived')
                FROM runs ORDER BY 4 DESC""")
            return [dict(id=i, goal=g, status=s, created=t, attention=a or ('stopped' if s=='stopped' else None),project=p,pinned=bool(pin),archived=bool(arc))
                    for i,g,s,t,a,p,pin,arc in rows]

    def start(self, goal, roles, routing=None, snapshot=None):
        with self.lock:
            run = dict(id=uuid.uuid4().hex, goal=goal, roles=deepcopy(roles),
                       steps=new_steps((routing or {}).get("shape")), created=time.time(), status="running")
            run.update(snapshot or {})
            run["baseCalls"]=len(run["steps"])
            if routing:
                run["routing"] = deepcopy(routing)
                if not allocate(run["routing"], run["steps"]):
                    raise ValueError("可用渠道的调用上限不足以完成任务，请调整分工与额度。")
            self.advance(run)
            return run

    def pause(self,rid):
        with self.lock:
            run=self.get(rid)
            if run["status"]!="running" or run.get("side"):
                raise ValueError("当前任务不能暂停")
            run["pauseAfter"]=True
            self.save(run)
            return run

    def advance(self, run, finished=False):
        rid = run["id"]
        if run.get("blocked") or run.get("pauseAfter") or (finished and run.get("staged")):
            states={s["status"] for s in run["steps"].values()}
            if "running" in states:
                self.save(run)
                return
            if "pending" in states or "failed" in states:
                run.update(status="stopped",checkpoint=run.get("blocked") or "已在阶段结束后暂停。可补充要求，再继续下一阶段。")
                self.stops.pop(rid,None)
                self.save(run)
                return
        consider(run)
        steps = run["steps"]
        routing = run.get("routing")
        if routing:
            plan = allocate(routing, steps)
            if plan is None:
                for s in steps.values():
                    if s["status"] == "pending" and all(steps[d]["status"] == "done" for d in s["needs"]):
                        s.update(status="failed", ended=time.time(), error="可用渠道或剩余调用次数不足。已保留成果，请检查上次错误和额度。")
            else:
                for k, provider in plan.items():
                    steps[k]["provider"] = provider
        jobs = []
        for key, step in steps.items():
            if step["status"] != "pending" or not all(steps[d]["status"] == "done" for d in step["needs"]):
                continue
            role = run["roles"][step["role"]]
            if step.get("provider"):
                role = dict(role, provider=step["provider"])
            step["started"] = time.time()
            step["steeringCount"]=len(run.get("steering",[]))
            prompt,info=packed_prompt(run,key)
            step.update(inputCopy=prompt,inputInfo=info,usage={},activity=[])
            if role["provider"] == "manual":
                step["status"] = "waiting"
            else:
                step["status"] = "running"
                if routing:
                    routing["attempts"].append(dict(key=key, provider=role["provider"], time=step["started"],inputInfo=info))
                stop = self.stops.setdefault(rid, threading.Event())
                jobs.append((rid, key, role, prompt, stop))
        states = {s["status"] for s in steps.values()}
        run["status"] = next((s for s in ("running", "waiting", "failed") if s in states), "done")
        if run["status"] != "running":
            self.stops.pop(rid, None)
        if run["status"]=="done":
            try:
                self.suggest(run)
            except (ValueError,sqlite3.Error):
                run["memoryWarning"]="未能生成记忆候选，原稿已保留。"
        self.save(run)
        for args in jobs:
            threading.Thread(target=self.execute, args=args, daemon=True).start()

    def single(self, run, key, provider, kind, note, prompt, limits):
        # Caller holds the scheduler lock. Add one attempt to the same durable budget.
        rid, step, started = run["id"], run["steps"][key], time.time()
        items = step.setdefault("extras", [])
        run["routing"]["attempts"].append(dict(key=key,provider=provider,time=started,extra=len(items)))
        run["routing"]["attempts"][-1]["inputInfo"]=describe(prompt,provider,parts=limits.get("parts"))
        items.append(dict(inputCopy=prompt,kind=kind,note=note,status="running",provider=provider,started=started))
        run.update(status="running",side=key)
        self.save(run)
        stop = self.stops[rid] = threading.Event()
        role = dict(run["roles"][step["role"]],provider=provider)
        threading.Thread(target=self.execute,args=(rid,key,role,prompt,stop,limits),daemon=True).start()
        return run

    def execute(self, rid, key, role, prompt, stop, limits=None):
        result, error, entry, expense = "", "", None, None
        usage = {}
        try:
            if stop.is_set():
                return
            record=self.get(rid)
            profile=record.get("profiles",{}).get(role["provider"],{})
            if role["provider"] == "deepseek":
                route=dict(limits or record.get("routing",{}))
                usage["billingModel"]=route["billingModel"]=profile.get("model","deepseek-flash")
                entry=self.ledger.reserve(rid,route,prompt)
            step=record["steps"][key]
            if limits is not None:step=step["extras"][-1]
            role=dict(role,_usage=usage,profile=profile,_report=self.reporter(rid,key,step.get("started"),limits is not None))
            result = self.invoke(role, prompt, stop).strip()
            if not result:
                raise ValueError("模型返回空内容，请检查接入配置。")
            if limits and "splice" in limits:
                before,after=limits["splice"]
                result=before+result+after
            if len(result) > 60000:
                raise ValueError("单步输出超过 60000 字，请缩小任务范围。")
        except Exception as exc:
            error = str(exc)[:500] or "调用失败"
        sid=usage.pop("_session",None)
        if entry:
            expense=self.ledger.settle(entry, usage)
        self.on_call(role["provider"])
        with self.lock:
            if stop.is_set():
                return
            run = self.get(rid)
            step = run["steps"][key]
            if limits is not None:
                step = step["extras"][-1]
            step.update(output="" if error else result, error=error, usage=usage, microCny=expense,
                        status="failed" if error else "done", ended=time.time())
            if run.get("routing"):
                attempt = next(a for a in reversed(run["routing"]["attempts"]) if a["key"]==key)
                attempt.update(status=step["status"],ended=step["ended"],usage=usage,profile=profile,microCny=expense)
                if sid and not error and role["provider"] in ("agy","claude"):
                    token=(rid,attempt["time"],key)
                    self.pending_windows.add(token)
                    threading.Thread(target=self.read_window,args=(token,sid,usage["model"]),daemon=True).start()
            if limits is not None:
                run.pop("side")
                run["status"] = "done"
                self.stops.pop(rid,None)
                self.save(run)
                return
            if not error and run.get("routing",{}).get("shape")=="full":
                if key.startswith(("review_", "revise")):
                    step["verdict"]=verdict(result)
                if key=="final":
                    run["acceptance"]=verdict(result)
                    if run.get("notice") or verdict(result)!="已验收":
                        run["acceptance"]="待核实"
            if error and overflow(error):
                run["blocked"]="上下文或输出超限，已暂停自动替补。保留已完成成果，继续时会精简输入。若输出过长，请先补充更小的交付范围。"
            elif error and run.get("routing") and not run.get("blocked"):
                routing = run["routing"]
                routing["excluded"].append(role["provider"])
                step.setdefault("previous", []).append(dict(provider=role["provider"], error=error, time=time.time()))
                step["status"] = "pending"
                if allocate(routing, run["steps"]) is None:
                    step["status"] = "failed"
                else:
                    step.update(error="", ended=None)
            self.advance(run,finished=True)

    def read_window(self,token,sid,model):
        """Late metadata must never retry generation, resurrect a task or replace another attempt."""
        rid,stamp,key=token
        try:
            info=agy_usage.window(providers.agy_path(),providers.cli_env(),sid,model)
            if not info:return
            with self.lock:
                run=self.get(rid)
                match=next((a for a in run["routing"]["attempts"] if a["key"]==key and a["time"]==stamp),None)
                if not match or match["usage"].get("model")!=model:return
                # A successful nonempty turn cannot have an empty context. Some resumed
                # sessions initially report an empty window while loading the transcript.
                if info.get("window_used")==0:info.pop("window_used")
                match["usage"].update(info)
                step=run["steps"][key]
                if "extra" in match:step=step["extras"][match["extra"]]
                if step["started"]==stamp:step["usage"].update(info)
                self.save(run)
        except Exception:
            # ACP is optional. Keep the counters even on timeout or unsupported versions.
            pass
        finally:
            with self.lock:self.pending_windows.discard(token)

    def submit(self, rid, key, output):
        with self.lock:
            run = self.get(rid)
            step = run["steps"][key]
            if step["status"] != "waiting":
                raise ValueError("该步骤当前不接受回复")
            step.update(status="done", output=output, ended=time.time())
            self.advance(run)
            return run

    def reroute(self, rid, key, provider):
        with self.lock:
            run = self.get(rid)
            if run.get("routing"):
                raise ValueError("自动任务受调用上限保护，不支持手动改派。")
            step = run["steps"][key]
            if step["status"] not in ("waiting", "failed"):
                raise ValueError("只能改派失败或等待接力的步骤")
            step.setdefault("previous", []).append({
                "provider": step.get("provider", run["roles"][step["role"]]["provider"]),
                "error": step["error"], "time": time.time()})
            step.update(status="pending", provider=provider, error="", ended=None)
            self.advance(run)
            return run

    def _stop(self, run, message):
        now = time.time()
        if run.get("dev",{}).get("parallel"):
            message="并行任务已中断，不会自动重试"
            run["checkpoint"]=message
            d=run["dev"]
            d["next"]="可在隔离终端重跑指定验证" if d["changed"] else "查看各组已保存的差异，结束后可重新分工"
            d["version"]+=1
        if run.get("side"):
            run["steps"][run.pop("side")]["extras"][-1].update(status="stopped",error=message,ended=now)
            run["routing"]["attempts"][-1].update(status="stopped",ended=now)
            run["status"] = "done"
            return
        run["status"] = "stopped"
        for key, step in run["steps"].items():
            if step["status"]=="running" and run.get("routing"):
                attempt = next(a for a in reversed(run["routing"]["attempts"]) if a["key"]==key)
                attempt.update(status="stopped",ended=now)
            if step["status"] in ("running", "waiting"):
                step.update(status="stopped", error=message, ended=time.time())

    def steer(self,rid,note):
        with self.lock:
            run=self.get(rid)
            if not run.get("routing") or run["status"] not in ("running","stopped","failed") or run.get("side"):
                raise ValueError("只可调整尚未完成的自动任务")
            if not any(s["status"] in ("pending","stopped","failed") for s in run["steps"].values()):
                raise ValueError("没有尚未发出的步骤，不会追加新调用")
            if len(run.setdefault("steering",[]))>=4:
                raise ValueError("每个任务最多补充 4 条要求")
            run["steering"].append(note)
            self.save(run)
            return run

    def cancel(self, rid):
        with self.lock:
            run = self.get(rid)
            if run["status"] not in ("running", "waiting"):
                raise ValueError("任务已结束")
            stop = self.stops.pop(rid, None)
            if stop:
                stop.set()
            self._stop(run, "已停止")
            self.save(run)
            return run

    def resume(self, rid):
        with self.lock:
            run = self.get(rid)
            if run["status"] not in ("stopped", "failed"):
                raise ValueError("只能继续已停止或失败的任务")
            run["archived"]=False
            run.pop("pauseAfter",None)
            run.pop("checkpoint",None)
            if run.pop("blocked",None):run["compactInput"]=True
            for step in run["steps"].values():
                if step["status"] in ("failed", "stopped"):
                    step.update(status="pending", error="", ended=None)
            if run.get("routing"):
                run["routing"]["excluded"] = []
                if allocate(run["routing"], run["steps"]) is None:
                    raise ValueError("已达到本次任务的调用上限，请复用目标并重新确认预算。")
            self.advance(run)
            return run

    def delete(self, rid):
        with self.lock:
            if self.get(rid)["status"] in ("running", "waiting"):
                raise ValueError("请先停止任务")
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("DELETE FROM runs WHERE id=?", (rid,))
