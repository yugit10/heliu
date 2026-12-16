"""Local workspace operations. Search only saved project data, never credentials or vaults."""
from contextlib import closing
import json
import sqlite3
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
            if run.get("archived") and run["status"] in ("running","waiting"):
                raise ValueError("运行中的任务不能归档")
            engine.save(run)
            return jsonify(ok=True)

    @app.post("/api/find")
    def search():
        from itertools import islice
        return jsonify(list(islice(find(engine.path,checked(payload().get("q"),100)),50)))
