"""Local, limited influence on an otherwise hard-capped assignment."""
import json
import sqlite3
from collections import Counter,defaultdict
from contextlib import closing


def stage(k):
    return k.split("_",1)[0]


def learn(path,project,p):
    if p["mode"]!="自动" or not p.get("adapt",True):
        return
    rows=defaultdict(Counter)
    with closing(sqlite3.connect(path)) as db:
        records=db.execute("""SELECT body FROM runs WHERE coalesce(json_extract(body,'$.project'),'')=?
            AND json_extract(body,'$.routing.group')=?
            ORDER BY json_extract(body,'$.created') DESC LIMIT 150""",(project,p["group"]))
        for body, in records:
            r=json.loads(body)
            if r["goal"].startswith("三家自动联调"):continue
            for a in r["routing"]["attempts"]:
                key,name=a["key"],a["provider"]
                if "extra" in a or a.get("status") not in ("done","failed") or name not in p["allowed"]:
                    continue
                s=r["steps"][key]
                row=rows[stage(key),name]
                row[a["status"]]+=1
                row["seconds"]+=max(0,a["ended"]-a["time"])
                if a["status"]=="done":
                    if key=="final" and a.get("time")==s.get("started") and r.get("firstReview") in ("pass","rework"):
                        row["reviewed"]+=1
                        row["firstPass"]+=int(r["firstReview"]=="pass")
                    if s.get("rating"):
                        row["stars"]+=s["rating"]
                        row["rated"]+=1
                    row["changes"]+=sum(x["kind"]=="revision" for x in s.get("extras",[]))
                    if s.get("microCny") is not None:
                        row["cost"]+=s["microCny"]/1e6
                        row["priced"]+=1
    evidence={}
    for (kind,name),r in rows.items():
        n=r["done"]+r["failed"]
        if n<5:continue
        rating=r["stars"]/r["rated"] if r["rated"]>=3 else None
        quality=(rating-3)*5 if rating else 0
        first=r["firstPass"]/r["reviewed"] if r["reviewed"]>=3 else None
        if first is not None:quality+=(first-.5)*8
        loss=18*r["failed"]/n+min(4,r["changes"]*4/n)+min(3,r["seconds"]/n/60)
        cost=r["cost"]/r["priced"] if r["priced"] else None
        if cost:loss+=min(3,3*cost/max(.01,p["taskCny"]))
        evidence.setdefault(kind,{})[name]=dict(samples=n,rating=rating,success=r["done"]/n,firstPass=first,
            seconds=r["seconds"]/n,changes=r["changes"],cost=cost,score=max(-14,min(10,round(quality-loss))))
    p["history"]=evidence
