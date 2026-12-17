"""Local task outcomes. No inferred approvals or subscription cost conversions."""
import json
import sqlite3
from contextlib import closing
from datetime import date, timedelta, datetime
from flask import jsonify, request
import dispatch


def connect(path):
    db=sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS delegations(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
    return db


def metric():
    return dict(tasks=0,finished=0,reviewed=0,firstPass=0,rework=0,calls=0,done=0,failed=0,
                stopped=0,elapsed=0,timed=0,tokens=0,metered=0,fee=0,unpriced=0)


def attempt(r,a):
    k=a["provider"]
    step=r.get("steps",{}).get(a.get("key"),{})
    if "extra" in a:
        extras=step.get("extras",[])
        step=extras[a["extra"]] if 0<=a["extra"]<len(extras) else {}
    if step.get("started")!=a.get("time") or step.get("provider",k)!=k:step={}
    u=a.get("usage") or step.get("usage") or {}
    p=a.get("profile") or step.get("profile") or r.get("profiles",{}).get(k) or {}
    name=u.get("model") or u.get("billingModel") or p.get("model") or "默认型号"
    key=(k,name,p.get("effort",""))
    out=metric()
    out["calls"]=1
    state=a.get("status",step.get("status"))
    if state in ("done","failed","stopped"):out[state]=1
    if a.get("ended") and a.get("time"):
        out.update(timed=1,elapsed=max(0,a["ended"]-a["time"]))
    if all(type(u.get(x))==int for x in ("prompt_tokens","completion_tokens")):
        out.update(metered=1,tokens=u["prompt_tokens"]+u["completion_tokens"])
    if k=="deepseek":
        fee=a.get("microCny",step.get("microCny"))
        if fee is None:out["unpriced"]=1
        else:out["fee"]=fee
    return key,out


def report(path,days="30",project="*",category="",source=""):
    if days not in ("month","7","30","0") or source not in ("","desktop","codex"):
        raise ValueError("筛选条件无效")
    start=date.today()
    start=start.replace(day=1) if days=="month" else start-timedelta(days=int(days)-1)
    since=datetime.combine(start,datetime.min.time()).timestamp() if days!="0" else 0
    total,models,kinds,recent=metric(),{},{},[]
    with closing(connect(path)) as db:
        for table,origin in (("runs","desktop"),("delegations","codex")):
            if source and source!=origin:continue
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(table,)).fetchone():continue
            for body, in db.execute(f"SELECT body FROM {table} WHERE json_extract(body,'$.created')>=?",(since,)):
                r=json.loads(body)
                if project!="*" and (r.get("project") or "")!=project:continue
                route=r.get("routing") or {}
                if not route.get("attempts") or r.get("goal","").startswith("三家自动联调"):continue
                kind=(route.get("decision") or {}).get("category") or dispatch.category(r["goal"])
                if category and kind!=category:continue
                d=r.get("dev") or {}
                if r["status"] in ("waiting","running") or d.get("plan",{}).get("state")=="review":continue
                complete=r["status"]=="done" and d.get("state") not in ("discarded","reverted")
                verdict=r.get("firstReview") or ("rework" if d.get("rework") else "")
                identifiers=set()
                group=kinds.setdefault(kind,metric())
                for a in route["attempts"]:
                    key,delta=attempt(r,a)
                    row=models.setdefault(key,metric())
                    for target in (total,group,row):
                        for k,v in delta.items():target[k]+=v
                    identifiers.add(key)
                for target in (total,group,*(models[key] for key in identifiers)):
                    target["tasks"]+=1
                    target["finished"]+=int(complete)
                    target["reviewed"]+=int(bool(verdict))
                    target["firstPass"]+=int(verdict=="pass")
                    target["rework"]+=int(verdict=="rework")
                recent.append(dict(id=r["id"],created=r["created"],title=r["goal"][:64],kind=kind,
                                   source=origin,complete=complete,verdict=verdict,calls=len(route["attempts"]),
                                   providers=sorted({k[0] for k in identifiers})))
    return dict(total=total,kinds=kinds,models=[dict(v,provider=k,model=m,effort=e) for (k,m,e),v in models.items()],
                recent=sorted(recent,key=lambda r:-r["created"])[:30])


def delegations(path):
    with closing(connect(path)) as db:
        return dict(items=[json.loads(row[0]) for row in db.execute(
            "SELECT json_remove(body,'$.output') FROM delegations ORDER BY json_extract(body,'$.created') DESC LIMIT 100")])


def register(app,engine,payload):
    @app.get("/api/delegations")
    def delegated():
        return jsonify(delegations(engine.path))

    @app.get("/api/delegations/<job>")
    def details(job):
        with closing(connect(engine.path)) as db:
            row=db.execute("SELECT body FROM delegations WHERE id=?",(job,)).fetchone()
            if not row:raise KeyError(job)
            return jsonify(json.loads(row[0]))

    @app.post("/api/delegations/<job>/clear")
    def clear(job):
        with closing(connect(engine.path)) as db,db:
            result=db.execute("""UPDATE delegations SET body=json_set(json_remove(body,'$.output','$.error','$.coordinator'),
                '$.goal','已清除正文') WHERE id=? AND json_extract(body,'$.status')!='running'""",(job,))
            if not result.rowcount:raise ValueError("请等待委派结束")
        return jsonify(ok=True)

    @app.post("/api/dispatch")
    def switch():
        mode=payload().get("strategy")
        if mode is None:raise ValueError("请选择策略")
        return jsonify(strategy=dispatch.strategy(engine.path,mode))

    @app.get("/api/performance")
    def performance_stats():
        q=request.args
        return jsonify(report(engine.path,q.get("days","30"),q.get("project","*"),q.get("category",""),q.get("source","")))

    @app.post("/api/feedback/<rid>")
    def feedback(rid):
        data=payload()
        value=data.get("value")
        if value not in ("pass","rework",""):raise ValueError("验收结果无效")
        def mark(r):
            if r["status"] not in ("done","stopped","failed") or not (r.get("routing") or {}).get("attempts"):
                raise ValueError("尚无可评价的交付")
            if value=="pass" and (r["status"]!="done" or (r.get("dev") or {}).get("state")=="discarded"):
                raise ValueError("尚未完成交付")
            r["firstReview"]=value
            if r.get("dev"):r["dev"]["rework"]=value=="rework"
        with engine.lock:
            if data.get("source")=="codex":
                with closing(connect(engine.path)) as db,db:
                    db.execute("BEGIN IMMEDIATE")
                    row=db.execute("SELECT body FROM delegations WHERE id=?",(rid,)).fetchone()
                    if not row:raise KeyError(rid)
                    r=json.loads(row[0])
                    mark(r)
                    db.execute("UPDATE delegations SET body=? WHERE id=?",(json.dumps(r),rid))
            else:
                r=engine.get(rid)
                mark(r)
                engine.save(r)
        return jsonify(r)
