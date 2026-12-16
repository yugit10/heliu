"""Explicitly scoped local memories. Candidates never enter prompts before confirmation."""
import json
import re
import sqlite3
import time
import uuid
import hashlib
from contextlib import closing
from flask import request,jsonify
from projects import checked

KINDS=("偏好","项目知识","决策","经验","任务进度","临时")
STATES=("用户确认","实际验证","待确认","模型推测","存在争议","已过期","已否决","已归档","回收站")
ACTIVE=STATES[:2]


def normalized(s):
    return re.sub(r'[\s，。！？,.!?]+','',s.casefold())


def state(row):
    if row["status"] in ACTIVE and row.get("expires") and row["expires"]<=time.time():
        return "已过期"
    return row["status"]


class Memory:
    def __init__(self,path,spaces):
        self.path,self.spaces=path,spaces
        with closing(sqlite3.connect(path)) as db,db:
            db.execute("CREATE TABLE IF NOT EXISTS memories(id TEXT PRIMARY KEY, scope TEXT, body TEXT)")
            db.execute("CREATE INDEX IF NOT EXISTS memories_scope ON memories(scope)")

    def scope(self,pid):
        if pid:
            self.spaces.get(checked(pid,32))
        return pid or ""

    def rows(self,pid):
        with closing(sqlite3.connect(self.path)) as db:
            items=[json.loads(r[0]) for r in db.execute("SELECT body FROM memories WHERE scope IN (?, '*')",(pid,))]
        for m in items:
            m["status"]=state(m)
        return sorted(items,key=lambda m:m["updated"],reverse=True)

    def save(self,pid,obj,source=None,run=None):
        if not isinstance(obj,dict):
            raise ValueError("记忆格式不正确")
        with self.spaces.lock:
            rows=self.rows(pid)
            old=next((m for m in rows if m["id"]==obj.get("id")),None)
            if obj.get("id") and not old:
                raise ValueError("记忆不属于当前项目")
            if old and old["updated"]!=obj.get("updated"):
                raise ValueError("该条记忆已更新，请重新打开")
            text=checked(obj.get("text"),1600)
            kind=obj.get("kind","项目知识")
            status=obj.get("status","待确认")
            if kind not in KINDS or status not in STATES:
                raise ValueError("无效的类型或状态")
            scope="*" if obj.get("shared") is True else pid
            if scope=="*" and kind!="偏好":
                raise ValueError("只允许显式共享用户偏好")
            expires=obj.get("expires",0)
            if type(expires) not in (int,float) or not 0<=expires<32503680000:
                raise ValueError("日期无效")
            now=time.time()
            if kind=="临时" and not expires:
                expires=now+86400
            m=old or dict(id=uuid.uuid4().hex,created=now,source=source or "手动记录",run=run,origin=pid)
            if old and old["scope"]=="*" and old["origin"]!=pid:
                raise ValueError("请在创建偏好的工作区编辑")
            for x in rows:
                if x["id"]!=m["id"] and normalized(text)==normalized(x["text"]) and x["scope"]==scope:
                    if source:return None
                    if status in ACTIVE and x["status"] in ACTIVE:
                        raise ValueError("已有相同内容的有效记忆")
            m.update(text=text,kind=kind,status=status,scope=scope,updated=now,expires=expires,
                     topic=checked(obj.get("topic",""),64,True))
            with closing(sqlite3.connect(self.path)) as db,db:
                self.put(db,m)
            return m

    @staticmethod
    def put(db,m):
        db.execute("INSERT OR REPLACE INTO memories VALUES (?,?,?)",
                   (m["id"],m["scope"],json.dumps(m,ensure_ascii=False)))

    def suggest(self,run):
        if not run.get("routing") or run["goal"].startswith("三家自动联调"):
            return
        for source,text,status in (("目标原文",run["goal"],"待确认"),
            ("最终稿摘录",run["steps"]["final"]["output"],"模型推测")):
            for line in re.split(r'[\n。；]',text):
                line=line.strip(" -*#")
                if 5<=len(line)<=300 and re.search(r"以后|今后|始终|每次|务必|请记住|已经确认|决定采用|不再使用|下次继续|验收通过",line):
                    if re.search(r'(?i)密钥|密码|token|api.key|sk-|ghp_',line):
                        continue
                    kind="任务进度" if "下次" in line else "决策" if "决定" in line else "偏好"
                    self.save(run.get("project",""),dict(text=line,kind=kind,status=status),source,run["id"])
                    break

    def select(self,pid,goal):
        return [m for m in self.rows(pid) if m["status"] in ACTIVE][:5]

    def attach(self,obj,snapshot,goal):
        key=self.scope(obj.get("project"))
        rows=self.select(key,goal) if obj.get("remember") is True else []
        exclude=obj.get("omit",[])
        if not isinstance(exclude,list):raise ValueError("记忆选择无效")
        used=[m for m in rows if m["id"] not in exclude]
        snapshot["references"]=used
        if used:
            snapshot["context"]=(snapshot.get("context","")+"\n已选记忆\n"+"\n".join(
                f'[{m["kind"]} · {m["status"]}] {m["text"]}' for m in used)).strip()
        if len(snapshot.get("context",""))>16000:
            raise ValueError("资料和记忆合计超过 16000 字，请减少引用")
        snapshot["digest"]=hashlib.sha256(snapshot.get("context","").encode()).hexdigest()
        if "digest" in obj and obj["digest"]!=snapshot["digest"]:
            raise ValueError("引用内容已变化，请重新确认")


def register(app,engine,spaces,payload):
    mem=Memory(engine.path,spaces)
    engine.suggest=mem.suggest

    @app.get("/api/memory")
    def items():
        return jsonify(mem.rows(mem.scope(request.args.get("project"))))

    @app.post("/api/memory")
    def edit():
        data=payload()
        pid=mem.scope(data.get("project"))
        rid=data.get("fromRun")
        if rid and (not isinstance(rid,str) or engine.get(rid).get("project","")!=pid):
            raise ValueError("任务与项目不符")
        return jsonify(mem.save(pid,data,"任务摘录" if rid else None,rid))

    @app.post("/api/memory/import")
    def import_batch():
        data=payload()
        pid=mem.scope(data.get("project"))
        entries=data.get("items")
        if not isinstance(entries,list) or len(entries)>500 or not all(isinstance(x,dict) for x in entries):
            raise ValueError("请导入最多 500 条 JSON 记忆")
        for m in entries:
            checked(m.get("text"),1600)
            if m.get("kind") not in KINDS:raise ValueError("未知类型")
        count=sum(bool(mem.save(pid,dict(text=m["text"],kind=m["kind"]),"本地导入")) for m in entries)
        return jsonify(count=count)
    return mem
