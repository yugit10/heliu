"""Read-only Codex import. Only user messages and final replies are eligible."""
import json
import os
from pathlib import Path
import re
import sqlite3
from contextlib import closing
import source_tree as tree
from projects import checked

FIELDS=("目标","架构","偏好","决策","已完成","进度","问题与教训","待办")
RULES=(("问题与教训",r"失败|教训|错误|未通过|报错|踩坑"),
       ("待办",r"下一步|待办|待验证|尚未|仍需|后续|TODO"),
       ("决策",r"决定|采用|选择了|确定|方案|改用|保留"),
       ("架构",r"架构|模块|框架|依赖|技术栈"),
       ("偏好",r"偏好|习惯|不要|希望|必须"),
       ("已完成",r"已完成|已更新|已实现|已修复|通过|已添加|已提交"))


def home():
    return Path(os.environ.get("CODEX_HOME",Path.home()/".codex")).resolve()


def local(raw):
    return Path(raw.removeprefix("\\\\?\\"))


def sessions():
    base=home()
    dbs=sorted((p for p in base.glob("state_*.sqlite") if re.fullmatch(r"state_\d+.sqlite",p.name)),
               key=lambda p:int(p.stem.split("_")[1]),reverse=True)
    if not dbs:return []
    try:
        with closing(sqlite3.connect(dbs[0].as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
            rows=db.execute("""SELECT id,cwd,substr(title,1,100),updated_at,rollout_path FROM threads
                            ORDER BY updated_at DESC LIMIT 1500""").fetchall()
    except sqlite3.Error:
        raise ValueError("暂时无法读取 Codex 会话索引，请检查版本与权限") from None
    result=[]
    for sid,cwd,title,stamp,raw in rows:
        if not raw or not cwd or not re.fullmatch("[a-fA-F0-9-]{32,40}",sid or ""):continue
        root,path=local(cwd),local(raw)
        if not root.is_absolute() or str(root).startswith("\\\\") or not path.name.endswith(sid+".jsonl"):continue
        if ".." in path.parts or not any(path.is_relative_to(base/x) for x in ("sessions","archived_sessions")):continue
        if tree.SENSITIVE.search((title or "").encode()):title="标题含敏感内容"
        result.append(dict(id=sid,root=str(root),title=title or "未命名会话",time=stamp,path=path))
    return result


def messages(row):
    p=row["path"]
    if not any(p.resolve().is_relative_to(home()/x) for x in ("sessions","archived_sessions")) or p.stat().st_nlink!=1:
        raise ValueError("会话路径无效")
    with p.open("rb") as f:
        meta=json.loads(f.readline(1024*1024))
        info=meta["payload"]
        if meta["type"]!="session_meta" or info["id"]!=row["id"] or local(info["cwd"])!=Path(row["root"]):
            raise ValueError("会话目录与索引不一致")
        start=f.tell()
        end=f.seek(0,2)
        cut=end-start>32*1024**2
        f.seek(max(start,end-32*1024**2))
        if cut:
            while part:=f.readline(65536):
                if part.endswith(b"\n"):break
        rows=[]
        while line:=f.readline(262144):
            if not line.endswith(b"\n") and len(line)==262144:
                cut=True
                while part:=f.readline(65536):
                    if part.endswith(b"\n"):break
                continue
            if b'"response_item"' not in line[:160]:continue
            try:record=json.loads(line)
            except ValueError:continue
            v=record.get("payload",{})
            if record.get("type")!="response_item" or v.get("type")!="message":continue
            role=v.get("role")
            if role not in ("user","assistant") or (role=="assistant" and v.get("phase") not in ("final_answer",None)):continue
            for block in v.get("content",[]):
                if block.get("type")!=("input_text" if role=="user" else "output_text"):continue
                text=block.get("text","").strip()
                if not text or text.startswith(("<","# AGENTS.md","::")) or tree.SENSITIVE.search(text.encode()):continue
                text=text.split("<oai-mem-citation>")[0].strip()
                if text:rows.append(dict(role=role,text=text[:3200]))
                if len(text)>3200:cut=True
    return rows[-60:],cut or len(rows)>60


def classify(rows):
    sections={k:[] for k in FIELDS}
    for row in rows:
        for line in row["text"].splitlines():
            line=line.strip(" \t*#-")
            if len(line)<4 or line.startswith(("|",chr(96)*3,"::")):continue
            kind=next((k for k,pat in RULES if re.search(pat,line)),"目标" if row["role"]=="user" else "进度")
            if line not in sections[kind]:sections[kind].append(line[:270])
    return {k:"\n".join(v[-3:]) for k,v in sections.items() if v}


def preview(ids):
    if not isinstance(ids,list) or not 1<=len(ids)<=5 or not all(isinstance(i,str) for i in ids):
        raise ValueError("请选择同一目录下的 1–5 条会话")
    chosen=[s for s in sessions() if s["id"] in ids]
    if len(chosen)!=len(ids) or len({Path(x["root"]) for x in chosen})!=1:
        raise ValueError("请核对项目与会话选择")
    rows=[]
    partial=False
    for x in reversed(chosen):
        try:batch,cut=messages(x)
        except (KeyError,AttributeError,TypeError,json.JSONDecodeError,OSError):
            raise ValueError("无法读取所选会话，请确认原会话仍在本机") from None
        rows.extend(batch)
        partial|=cut
    if not rows:raise ValueError("没有可提取的对话，请尝试其他会话或手动填写项目记忆")
    return dict(root=chosen[0]["root"],sections=classify(rows),messages=rows,partial=partial)


def checked_book(obj):
    if not isinstance(obj,dict) or set(obj)-set(FIELDS):raise ValueError("项目记忆栏目不正确")
    book={k:checked(v,2000,True) for k,v in obj.items() if v}
    if tree.SENSITIVE.search(json.dumps(book,ensure_ascii=False).encode()):raise ValueError("记忆含疑似密钥，请清理后保存")
    return book


def journal(path,pid):
    with closing(sqlite3.connect(path)) as db:
        rows=db.execute("""SELECT json_extract(body,'$.goal'),json_extract(body,'$.dev.summary'),
            json_extract(body,'$.dev.next'),json_extract(body,'$.dev.changed'),json_extract(body,'$.created')
            FROM runs WHERE json_extract(body,'$.project')=? AND json_extract(body,'$.dev.state')='applied'
            ORDER BY 5 DESC LIMIT 8""",(pid,)).fetchall()
    return [dict(goal=g[:240],summary=s[:450],next=n[:250],files=json.loads(files),time=t)
            for g,s,n,files,t in rows]


def recall(p,jobs,goal):
    terms=set(re.findall(r"[a-z0-9_]{3,}|[\u4e00-\u9fff]{2}",goal.lower()))
    candidates=[]
    for k in FIELDS:
        v=p.get("book",{}).get(k,"")
        if v:candidates.append((k,v))
    if p.get("memory"):candidates.append(("项目背景",p["memory"]))
    for job in jobs:
        candidates.append(("已写入",job["goal"]+" · "+job["summary"]+" · "+", ".join(job["files"])[:350]+" · 后续 "+job["next"]))
    def score(pair):
        k,v=pair
        return (10 if k in ("偏好","决策") else 0)+sum(t in v.lower() for t in terms)
    return "\n".join(k+" · "+v[:650] for k,v in sorted(candidates,key=score,reverse=True))[:4200]
