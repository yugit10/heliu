"""Selected UTF-8 project files and a private bare Git repository per task."""
from pathlib import Path
import ast
import codecs
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time

EXT=set("""py pyw js jsx ts tsx mjs cjs css scss less html htm vue svelte md txt rst csv json jsonc
yaml yml toml xml sql go rs java kt kts dart swift cs cpp c h hpp rb php lua r sh ps1 gradle
properties ini cfg proto tex ipynb""".split())
SKIP=set("node_modules target venv env vendors vendor out dist build coverage __pycache__ bin obj runtime site-packages desktop-app".split())
SECRET=re.compile(r"(?i)(?:^|[._-])(secrets?|credentials?|passwords?|tokens?|auth|id_rsa|private|api[_-]?key|keystore|service[_-]?account)(?:[._-]|$)")
SENSITIVE=re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:sk-|gh[pousr]_|github_pat_|AIza)[\w-]{20,}|(?i:(?:api[_-]?key|access[_-]?token|password|client_secret)\s*['\"]?\s*[:=]\s*['\"][\w/+=.-]{10,})")
MAX_BYTES=400000


def plain(p):
    return not p.is_symlink() and not p.is_junction()


def directory(raw):
    if not isinstance(raw,str) or raw.startswith(("\\\\","//")) or "\x00" in raw:
        raise ValueError("请选择本机文件夹")
    p=Path(raw)
    if not p.is_absolute() or not p.is_dir() or p==Path(p.anchor) or not plain(p):
        raise ValueError("请选择存在的本机工程目录，不能选择磁盘根目录或链接")
    return p.resolve(strict=True)


def eligible(part):
    return (part and not part.startswith(".") and not part.endswith((" ","."))
            and not re.search(r'[\x00-\x1f\\:<>|"?*~]',part)
            and part.casefold() not in SKIP and not SECRET.search(part)
            and not re.match(r"(?i)^(?:con|nul|prn|aux|com\d|lpt\d)(?:\.|$)",part))


def allowed(name):
    return (isinstance(name,str) and 0<len(name)<=240 and all(eligible(s) for s in name.split("/"))
            and (Path(name).suffix.lower()[1:] in EXT or Path(name).name in ("Makefile","Dockerfile")))


def locate(root,name):
    if not allowed(name):raise ValueError("仅可访问工程内允许的文本文件")
    path=root
    for part in name.split("/"):
        path=path/part
        if not plain(path):raise ValueError("不允许链接或目录联接")
    if any((p/".git").exists() for p in path.parents if p!=root and p.is_relative_to(root)):
        raise ValueError("请单独打开嵌套仓库")
    if not path.parent.is_dir() or not path.resolve().is_relative_to(root):
        raise ValueError("请使用工程中已有的目录")
    if path.exists() and (not path.is_file() or path.stat().st_nlink!=1):
        raise ValueError("不支持硬链接或特殊文件")
    return path


def read(root,name):
    path=locate(root,name)
    if not path.exists():return None
    with path.open("rb") as f:data=f.read(MAX_BYTES+1)
    validate(name,data)
    return data


def validate(name,data):
    if len(data)>MAX_BYTES or b"\0" in data or SENSITIVE.search(data):
        raise ValueError(name+" 超过 400 KB、为二进制或包含疑似密钥")
    try:return data.decode("utf-8-sig")
    except UnicodeError:raise ValueError(name+" 不是 UTF-8 文本") from None


def git(folder,args,data=b"",codes=(0,)):
    env={k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_") and k not in ("HELIU_SESSION","DEEPSEEK_API_KEY")}
    env.update(GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT="0",
               GIT_NO_LAZY_FETCH="1",GIT_ATTR_NOSYSTEM="1",LC_ALL="C")
    exe=shutil.which("git")
    if not exe:raise ValueError("需要安装 Git 并重启合流")
    try:
        result=subprocess.run([exe,"-c","core.hooksPath="+os.devnull,"-c","core.fsmonitor=false",
            "-c","core.quotePath=false",*args],cwd=folder,env=env,input=data,capture_output=True,timeout=20,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0)
    except (OSError,subprocess.TimeoutExpired):
        raise ValueError("无法运行 Git，请检查安装和磁盘权限") from None
    if result.returncode not in codes:raise ValueError("Git 读取或保存失败，请检查目录权限与版本库状态")
    return result.stdout


def ignored(root,names):
    if not names:return set()
    data=b"".join(n.encode()+b"\0" for n in names)
    args=["check-ignore","--no-index","-z","--stdin"]
    if any((p/".git").exists() for p in [root,*root.parents]):
        result=git(root,args,data,(0,1))
    elif any((folder/".gitignore").exists() for folder in {root,*[p for n in names for p in (root/n).parents if p.is_relative_to(root)]}):
        with tempfile.TemporaryDirectory() as temp:
            git(temp,["init","--bare","--template=","."])
            result=git(root,["--git-dir="+temp,"--work-tree="+str(root),*args],data,(0,1))
    else:return set()
    return set(filter(None,result.decode().split("\0")))


def listing(root):
    files=[]
    for folder,dirs,names in os.walk(root):
        base=Path(folder)
        dirs[:]=sorted(d for d in dirs if eligible(d) and plain(base/d) and not (base/d/".git").exists())
        for name in sorted(names):
            path=base/name
            rel=path.relative_to(root).as_posix()
            if not allowed(rel) or not plain(path):continue
            try:
                st=path.stat()
                if st.st_size<=MAX_BYTES and st.st_nlink==1 and stat.S_ISREG(st.st_mode):
                    files.append(dict(name=rel,size=st.st_size))
            except OSError:continue
            if len(files)>=6000:break
        if len(files)>=6000:break
    hidden=ignored(root,[f["name"] for f in files])
    return dict(files=[f for f in files if f["name"] not in hidden],limited=len(files)>=6000)


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


class Archive:
    """No checkout, hooks, filters, remotes or changes to the source repository's index."""
    def __init__(self,db,rid):
        if not re.fullmatch("[0-9a-f]{32}",rid):raise ValueError("任务编号无效")
        self.path=Path(db).parent/"snapshots"/(rid+".git")

    def save(self,files,parent=None):
        if not parent:
            self.path.mkdir(parents=True,exist_ok=False)
            git(self.path,["init","--bare","--template=","--initial-branch=main","."])
        ref="refs/heads/snapshot-"+os.urandom(8).hex()
        buf=bytearray(f"commit {ref}\ncommitter Heliu <local@heliu.invalid> {int(time.time())} +0000\ndata 8\nsnapshot\n".encode())
        if parent:buf.extend(("from "+parent+"\n").encode())
        buf.extend(b"deleteall\n")
        for name,body in sorted(files.items()):
            if body is None:continue
            if not allowed(name):raise ValueError("文件路径不合法")
            buf.extend(f"M 100644 inline {name}\ndata {len(body)}\n".encode())
            buf.extend(body+b"\n")
        git(self.path,["fast-import","--quiet"],bytes(buf)+b"\ndone\n")
        return git(self.path,["rev-parse",ref]).decode().strip()

    def load(self,commit,names):
        if not re.fullmatch("[a-f0-9]{40,64}",commit):raise ValueError("快照编号无效")
        rows=git(self.path,["ls-tree","-rz",commit]).split(b"\0")
        objects={}
        for row in filter(None,rows):
            attrs,name=row.split(b"\t",1)
            objects[name.decode()]=attrs.split()[2]
        data=git(self.path,["cat-file","--batch"],b"".join(k+b"\n" for k in objects.values()))
        files=dict.fromkeys(names)
        for name,oid in objects.items():
            header,_,data=data.partition(b"\n")
            if name not in files or not header.startswith(oid+b" blob "):raise ValueError("快照校验失败")
            size=int(header.split()[-1])
            files[name],data=data[:size],data[size+1:]
            if len(files[name])!=size:raise ValueError("快照缺少数据")
        return files

    def remove(self):
        if not self.path.exists():return
        if not plain(self.path) or not plain(self.path.parent) or self.path.resolve().parent!=self.path.parent.resolve():
            raise ValueError("快照目录异常")
        def clear_readonly(fn,name,exc):
            path=Path(name)
            if (not isinstance(exc,PermissionError) or fn not in (os.remove,os.unlink)
                    or not plain(path) or not path.resolve().is_relative_to(self.path.resolve())
                    or not path.is_file() or path.stat().st_nlink!=1):
                raise exc
            path.chmod(stat.S_IWRITE)
            fn(path)
        shutil.rmtree(self.path,onexc=clear_readonly)

    def diff(self,base,head):
        return git(self.path,["diff","--no-ext-diff","--no-textconv","--no-color",base,head,"--"]).decode("utf8","replace")


def replace(files,changes,writable,limit=1500000):
    if not isinstance(changes,list) or len(changes)>40:raise ValueError("单轮最多 40 项修改")
    result=files.copy()
    for change in changes:
        if not isinstance(change,dict):raise ValueError("修改格式错误")
        name,old,new=(change.get(k) for k in ("path","before","after"))
        if name not in writable or not isinstance(old,str) or not isinstance(new,str):
            raise ValueError("修改超出可写文件范围或格式不符")
        raw=result[name]
        old,new=old.replace("\r\n","\n"),new.replace("\r\n","\n")
        source=validate(name,raw or b"").replace("\r\n","\n")
        if old and source.count(old)!=1:raise ValueError(name+" 原文未唯一匹配，请提供更多相邻行")
        if not old and source:raise ValueError(name+" 不是空文件，不能直接覆盖")
        text=source.replace(old,new,1) if old else new
        if not text.strip():raise ValueError("不允许清空文件")
        if raw and b"\r\n" in raw:text=text.replace("\n","\r\n")
        result[name]=(codecs.BOM_UTF8 if raw and raw.startswith(codecs.BOM_UTF8) else b"")+text.encode()
        validate(name,result[name])
    if sum(len(v or b"") for v in result.values())>limit:raise ValueError("选中文件超出快照容量")
    return result


def checks(before,after):
    notes=[]
    for name,body in after.items():
        if body==before[name]:continue
        text=validate(name,body)
        try:
            if name.lower().endswith((".py",".pyw")):
                ast.parse(text);label="Python 语法"
            elif name.lower().endswith(".json"):
                json.loads(text);label="JSON 格式"
            else:label="文本与路径"
        except (ValueError,SyntaxError,RecursionError) as exc:
            raise ValueError(name+" 第 "+str(getattr(exc,"lineno","?"))+" 行语法检查失败") from None
        notes.append(name+" · "+label+"通过")
    return notes


def put(root,name,expected,body):
    path=locate(root,name)
    if read(root,name)!=expected:raise ValueError(name+" 已被外部修改，写入已取消")
    if body is None:
        # Only used to undo creation of a previously absent file with matching bytes.
        path.unlink()
        return
    fd,tmp=tempfile.mkstemp(prefix=".heliu-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as out:
            out.write(body)
            out.flush()
            os.fsync(out.fileno())
        if expected is not None:shutil.copymode(path,tmp)
        if read(root,name)!=expected:raise ValueError(name+" 写入前发生变化")
        if expected is None:
            os.link(tmp,path)
        else:os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def exchange(root,source,target,recover=False):
    changed=[n for n in source if source[n]!=target[n]]
    if not changed:raise ValueError("没有可应用的修改")
    if ignored(root,changed):raise ValueError("忽略规则已变化，请检查文件")
    todo=[]
    for name in changed:
        actual=read(root,name)
        if recover and actual==target[name]:continue
        if actual!=source[name]:raise ValueError(name+" 已在外部修改。为保留你的工作，操作已取消")
        todo.append(name)
    completed=[]
    try:
        for name in todo:
            put(root,name,source[name],target[name])
            completed.append(name)
    except Exception:
        for name in reversed(completed):
            put(root,name,target[name],source[name])
        raise
