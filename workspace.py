"""Local workspace operations. Search only saved project data, never credentials or vaults."""
from contextlib import closing
import json
import sqlite3
import providers
from flask import jsonify,request
from projects import checked


def find(path,q):
    needle=q.casefold()
    with closing(sqlite3.connect(path)) as db:
        for table in ("projects","memories","runs"):
            for body, in db.execute("SELECT body FROM "+table+" ORDER BY rowid DESC"):
                item=json.loads(body)
                if table=="projects":
                    fields=[(None,item["name"]+" "+item["memory"])]
                    fields.extend((k,f["name"]+" "+f["text"]) for k,f in item["files"].items())
                    pid=item["id"]
                elif table=="memories":
                    if item["status"]=="回收站":continue
                    fields=[(None,item["text"])]
                    pid=item["origin"]
                else:
                    fields=[(None,item["goal"])]
                    fields.extend((k,s.get("output") or "") for k,s in item["steps"].items())
                    pid=item.get("project")
                for key,value in fields:
                    i=value.casefold().find(needle)
                    if i>=0:
                        yield dict(type=table,id=item["id"],project=pid,key=key,text=value[max(i-18,0):i+65])
                        break


def register(app,engine,payload):
    @app.post("/api/runs/<rid>/organize")
    def organize(rid):
        data=payload()
        with engine.lock:
            run=engine.get(rid)
            for k in ("archived","pinned"):
                if type(data.get(k)) is bool:run[k]=data[k]
            if run.get("archived") and run.get("dev",{}).get("state") in ("draft","applying","undoing"):
                raise ValueError("请先处理隔离中的修改")
            if run.get("archived") and run["status"] in ("running","waiting"):
                raise ValueError("运行中的任务不能归档")
            engine.save(run)
            return jsonify(ok=True)

    @app.post("/api/find")
    def search():
        from itertools import islice
        return jsonify(list(islice(find(engine.path,checked(payload().get("q"),100)),50)))

    with closing(sqlite3.connect(engine.path)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS desktop(key TEXT PRIMARY KEY, body TEXT)")

    @app.route("/api/desktop",methods=["GET","POST"])
    def desktop():
        with closing(sqlite3.connect(engine.path)) as db,db:
            if request.method=="GET":
                return jsonify({k:json.loads(v) for k,v in db.execute("SELECT key,body FROM desktop")})
            obj=payload()
            key=checked(obj.get("key"),50)
            value=obj.get("value")
            if not isinstance(value,dict):raise ValueError("设置格式错误")
            if key=="prefs":
                prefs=providers.profiles(value.get("profiles",{})) if "profiles" in value else None
                value={k:v for k,v in value.items() if k in ("theme","width","mask","compact","alerts","project") and type(v) in (bool,int,str)}
                if prefs is not None:value["profiles"]=prefs
            elif key.startswith("draft:"):
                value={k:v for k,v in value.items() if k in ("goal","accept","important","economy","size","remember","compactInput","extract","staged") and type(v) in (str,bool)}
                if not (value.get("goal") or value.get("accept")):
                    db.execute("DELETE FROM desktop WHERE key=?",(key,))
                    return jsonify(ok=True)
            else:raise ValueError("未知设置")
            db.execute("INSERT OR REPLACE INTO desktop VALUES (?,?)",(key,json.dumps(value,ensure_ascii=False)))
            return jsonify(ok=True)
