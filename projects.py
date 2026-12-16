"""Project-local notes and immutable evidence snapshots for every run."""
import sqlite3
import json
import time
import uuid
import threading
import re
from contextlib import closing
from flask import jsonify
from routing import policy


def checked(value, length, optional=False):
    if not isinstance(value,str) or len(value)>length or (not optional and not value.strip()):
        raise ValueError(f"请检查内容，长度上限 {length} 字")
    return value.strip()


class Projects:
    def __init__(self,path):
        self.path=path
        self.lock=threading.RLock()
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, body TEXT)")

    def items(self):
        with closing(sqlite3.connect(self.path)) as db:
            return [json.loads(row[0]) for row in db.execute("SELECT body FROM projects ORDER BY rowid")]

    def get(self, pid):
        with closing(sqlite3.connect(self.path)) as db:
            row=db.execute("SELECT body FROM projects WHERE id=?",(pid,)).fetchone()
        if not row:
            raise ValueError("项目不存在")
        return json.loads(row[0])

    def save(self,p):
        p["updated"]=time.time()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO projects VALUES (?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",
                       (p["id"],json.dumps(p,ensure_ascii=False)))
        return p

    def snapshot(self,obj):
        pid=obj.get("project")
        if not pid:
            if obj.get("files"):
                raise ValueError("请先选择项目")
            return {}
        p=self.get(checked(pid,32))
        files=obj.get("files",[])
        if not isinstance(files,list) or len(files)>12 or any(not isinstance(f,str) or f not in p["files"] for f in files):
            raise ValueError("资料与当前项目不匹配")
        selected=[p["files"][x] for x in dict.fromkeys(files)]
        memo=p["memory"] if obj.get("remember") is True else ""
        parts=([f"项目记忆\n{memo}"] if memo else []) + [f"资料《{f['name']}》\n{f['text']}" for f in selected]
        context="\n\n".join(parts)
        if len(context)>16000:
            raise ValueError("引用的项目资料共超过 16000 字，请减少选中内容或先摘录片段。")
        return dict(project=pid,projectName=p["name"],context=context,
                    sources=[f["name"] for f in selected],memoryUsed=bool(memo))


def register(app,path,payload,validate_roles):
    store=Projects(path)

    @app.get("/api/projects")
    def projects():
        return jsonify(store.items())

    @app.post("/api/projects")
    def update_project():
        data=payload()
        with store.lock:
            p=store.get(checked(data["id"],32)) if data.get("id") else dict(id=uuid.uuid4().hex,files={},memory="")
            p["name"]=checked(data.get("name"),48)
            p["memory"]=checked(data.get("memory",""),8000,True)
            if data.get("roles"):
                p["roles"]=validate_roles(data["roles"])
            if data.get("settings"):
                p["settings"]=policy(data["settings"])
            return jsonify(store.save(p))

    @app.post("/api/projects/<pid>/files")
    def add_file(pid):
        obj=payload()
        with store.lock:
            p=store.get(pid)
            if obj.get("remove"):
                del p["files"][checked(obj["remove"],32)]
            else:
                if len(p["files"])>=40:
                    raise ValueError("每个项目最多 40 份资料")
                name=checked(obj.get("name"),120)
                text=checked(obj.get("text"),80000)
                if re.search(r"(?i)^(\.env|.*\.(pem|key|dpapi))",name) or "\x00" in text:
                    raise ValueError("不能导入密钥或二进制资料")
                p["files"][uuid.uuid4().hex]=dict(name=name,text=text,created=time.time())
            return jsonify(store.save(p))

    return store
