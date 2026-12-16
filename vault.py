"""Local Markdown index, scoped to an explicitly chosen project and folder."""
from datetime import date
from pathlib import Path
from contextlib import closing
import hashlib
import json
import sqlite3
import threading
import uuid
import os
import re
from flask import jsonify,request
from projects import checked
from memory import tokens


def root_path(raw):
    if not isinstance(raw,str) or raw.startswith(("\\\\","//")):
        raise ValueError("请选择本机 Obsidian 文件夹")
    path=Path(raw)
    if not path.is_absolute() or not (path/".obsidian").is_dir():
        raise ValueError("需要包含 .obsidian 的本机知识库绝对路径")
    return path.resolve()


def clean(path):
    return not path.is_symlink() and not path.is_junction() and not path.name.startswith(".")


def discover():
    # Read only the desktop application's registry. Never crawl disks for vaults.
    base=os.getenv("APPDATA")
    if not base:return {}
    try:
        file=Path(base)/"obsidian"/"obsidian.json"
        if file.stat().st_size>1024*1024:return {}
        data=json.loads(file.read_text(encoding="utf-8-sig")).get("vaults",{})
    except (OSError,ValueError,AttributeError):
        return {}
    roots={}
    if isinstance(data,dict):
        for key,item in data.items():
            try:
                if key:roots[key]=str(root_path(item.get("path")))
            except (AttributeError,ValueError,OSError,RuntimeError):
                continue
    return roots


class Vault:
    def __init__(self,path,spaces):
        self.path,self.spaces=path,spaces
        self.lock=threading.RLock()
        self.index={}
        with closing(sqlite3.connect(path)) as db,db:
            db.execute("CREATE TABLE IF NOT EXISTS vaults(scope TEXT PRIMARY KEY, root TEXT)")

            db.execute("CREATE TABLE IF NOT EXISTS vault_links(scope TEXT PRIMARY KEY, ident TEXT)")

    def sync(self,pid):
        found=discover()
        with self.lock,closing(sqlite3.connect(self.path)) as db,db:
            row=db.execute("SELECT root,ident FROM vaults LEFT JOIN vault_links USING(scope) WHERE scope=?",(pid,)).fetchone()
            name,key=row or ("",None)
            if not row and len(found)==1:
                key=next(iter(found))
            if name and not key:
                key=next((k for k,v in found.items() if os.path.normcase(v)==os.path.normcase(name)),None)
            if key in found:
                if name!=found[key]:
                    name=found[key]
                    db.execute("INSERT OR REPLACE INTO vaults VALUES (?,?)",(pid,name))
                    self.index.pop(pid,None)
                if not row or key!=row[1]:
                    db.execute("INSERT OR REPLACE INTO vault_links VALUES (?,?)",(pid,key))
            return dict(root=name,paths=list(found.values()),linked=key in found)

    def root(self,pid):
        return self.sync(pid)["root"]

    def connect(self,pid,value):
        name=str(root_path(value)) if value else ""
        with self.lock,closing(sqlite3.connect(self.path)) as db,db:
            db.execute("INSERT OR REPLACE INTO vaults VALUES (?,?)",(pid,name))
            db.execute("DELETE FROM vault_links WHERE scope=?",(pid,))
            self.index.pop(pid,None)
        return name

    def search(self,pid,q,refresh=False):
        with self.lock:
            root=root_path(self.root(pid))
            if pid not in self.index or refresh:
                self.index[pid]=self.scan(root)
            entries,truncated=self.index[pid]
            results=[]
            query=tokens(q)
            for key,(name,part,terms) in entries.items():
                score=10*int(q.lower() in (name+" "+part).lower())+len(terms&query)
                if score:
                    results.append(dict(id=key,name=name,text=part,score=score))
            results.sort(key=lambda r:-r["score"])
            return dict(results=results[:12],limited=truncated,total=len(entries))

    @staticmethod
    def scan(root):
        entries={}
        size=0
        for base,dirs,files in os.walk(root):
            dirs[:]=sorted(d for d in dirs if clean(Path(base)/d) and d not in ("node_modules","venv"))
            for name in sorted(files):
                if not name.lower().endswith(".md"):continue
                path=Path(base)/name
                try:
                    if not clean(path) or not path.resolve().is_relative_to(root) or path.stat().st_size>512000:continue
                    text=path.read_text(encoding="utf-8-sig")
                except (OSError,UnicodeError):
                    continue
                rel=path.relative_to(root).as_posix()
                for n in range(0,len(text),650):
                    part=text[n:n+650].strip()
                    if not part:continue
                    key=hashlib.sha256((rel+str(n)+part).encode()).hexdigest()
                    entries[key]=(rel,part,tokens(rel+" "+part))
                    size+=len(part)
                    if size>=1000000 or len(entries)>=4000:return entries,True
        return entries,False

    def attach(self,obj,snapshot):
        ids=obj.get("notes",[])
        if not ids:return
        pid=obj.get("project") or ""
        with self.lock:
            self.sync(pid)
            index=self.index.get(pid,({},False))[0]
            if not isinstance(ids,list) or len(ids)>6 or any(not isinstance(x,str) or x not in index for x in ids):
                raise ValueError("摘录已变化或超过 6 段，请重选")
            for key in dict.fromkeys(ids):
                name,part,_=index[key]
                snapshot.setdefault("sources",[]).append(name)
                snapshot["context"]=snapshot.get("context","")+"\n笔记《"+name+"》\n"+part

    def write(self,pid,obj):
        with self.lock:
            root=root_path(self.root(pid))
            if obj.get("confirm")!=str(root):
                raise ValueError("请确认写入目录")
            text=checked(obj.get("text"),60000)
            title=checked(obj.get("title"),100)
            target=root/"inbox"
            if not clean(target) or target.resolve().parent!=root:
                raise ValueError("不允许写入链接目录")
            target.mkdir(exist_ok=True)
            name=date.today().isoformat()+"-heliu-"+uuid.uuid4().hex[:12]+".md"
            stamp=date.today().isoformat()
            with (target/name).open("x",encoding="utf8") as f:
                f.write(f"---\ntitle: {json.dumps(title,ensure_ascii=False)}\ncreated: {stamp}\nupdated: {stamp}\ntags: [合流]\nstatus: draft\n---\n\n# {title}\n\n{text}\n")
            self.index.pop(pid,None)
            return "inbox/"+name


def register(app,engine,spaces,payload):
    store=Vault(engine.path,spaces)

    @app.route("/api/vault",methods=["GET","POST"])
    def access():
        obj=request.args if request.method=="GET" else payload()
        pid=obj.get("project") or ""
        if pid:spaces.get(checked(pid,32))
        try:
            if request.method=="GET":return jsonify(store.sync(pid))
            if obj.get("action")=="connect":
                return jsonify(root=store.connect(pid,obj.get("path")))
            if obj.get("action")=="search":
                return jsonify(store.search(pid,checked(obj.get("query"),120),obj.get("refresh") is True))
            if obj.get("action")=="write":
                return jsonify(file=store.write(pid,obj))
        except OSError:
            raise ValueError("不能访问所选文件夹，请检查权限和文件路径") from None
        raise ValueError("请指定操作")
    return store
