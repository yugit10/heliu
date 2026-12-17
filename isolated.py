"""Run a user-authorized command over an immutable snapshot in a disposable copy."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import time
import re

import source_tree as tree

APP=Path(__file__).resolve().parent/"desktop-app"
PRESETS={
    "docs":"文档文本检查",
    "compile":"python -m compileall -q .",
    "unit":"python -m unittest discover -v",
    "tests":"python -m unittest discover -s tests -v",
    "node":"node --test --test-isolation=none",
}


def command(value):
    if not isinstance(value,str) or not 1<=len(value)<=500 or any(ord(c)<32 for c in value):
        raise ValueError("请检查验证命令")
    tool,_,args=value.strip().partition(" ")
    if tree.SENSITIVE.search(value.encode()):raise ValueError("请勿在命令中输入密钥")
    if tool not in ("python","node") or not args.strip():
        raise ValueError("验证命令须以 python 或 node 开头")
    return tool,args


def run(files,value):
    if value==PRESETS["docs"]:
        count=0
        issues=[]
        for name,raw in files.items():
            if raw is None or not name.lower().endswith((".md",".rst",".txt")):continue
            text=tree.validate(name,raw)
            count+=1
            if not text.strip():issues.append(name+" 内容为空")
            if re.search(r"^(?:<<<<<<<|>>>>>>>)(?:\s|$)",text,re.M):issues.append(name+" 存在冲突标记")
        if not count:raise ValueError("未找到可检查的文档")
        return dict(command=value,code=None,status="文档检查失败" if issues else "文档检查通过",seconds=0,
                    output="\n".join(issues) or f"{count} 份文档通过 UTF-8、非空及冲突标记检查。未核实事实或引用。")
    tool,args=command(value)
    runner=APP/"Runner.exe"
    if not runner.is_file():raise ValueError("请先构建合流的隔离执行器")
    now=time.monotonic()
    with tempfile.TemporaryDirectory(prefix="heliu-test-",ignore_cleanup_errors=True) as temp:
        root=Path(temp)
        work=root/"work"
        bin_dir=root/"bin"
        work.mkdir()
        bin_dir.mkdir()
        for name,data in files.items():
            if not tree.allowed(name):raise ValueError("验证文件名无效")
            if data is None:continue
            path=work/name
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open("xb") as f:f.write(data)
        if tool=="python":
            for f in (APP/"runtime").iterdir():
                if f.is_file() and (f.suffix in (".zip",".dll",".pyd") or f.name=="python.exe"):
                    shutil.copyfile(f,bin_dir/f.name)
            (bin_dir/"python313._pth").write_text("python313.zip\n.\n../work\n",encoding="ascii")
            args="-I -X utf8 "+args
        else:
            exe=shutil.which("node.exe")
            if not exe:raise ValueError("没有找到 node.exe")
            shutil.copyfile(exe,bin_dir/"node.exe")
            if args.startswith("--test") and "--test-isolation=" not in args:args="--test-isolation=none "+args
            args="--preserve-symlinks --preserve-symlinks-main "+args
        system=os.environ["SystemRoot"]
        env=dict(SystemRoot=system,WINDIR=system,TEMP=str(work),TMP=str(work),
                 PATH=str(bin_dir)+";"+system+"\\System32")
        env.update({k:os.environ[k] for k in ("LOCALAPPDATA","USERPROFILE","APPDATA","ProgramData","ProgramFiles") if k in os.environ})
        try:
            proc=subprocess.run([str(runner),temp,tool,args],cwd=root,env=env,timeout=60,
                                creationflags=subprocess.CREATE_NO_WINDOW,capture_output=True)
        except subprocess.TimeoutExpired:
            raise ValueError("隔离执行超时，已终止") from None
        if proc.returncode or not proc.stdout.strip().lstrip(b"-").isdigit():
            cause=proc.stderr.strip()
            raise ValueError({b"timeout":"命令超过 45 秒",b"output limit":"输出超过 1 MB"}.get(
                cause,"无法启动 Windows AppContainer，未在宿主执行"))
        with (root/"log").open("rb") as log:
            log.seek(max(0,log.seek(0,2)-12000))
            data=log.read(12000)
        output="包含疑似密钥，日志已隐藏" if tree.SENSITIVE.search(data) else data.decode("utf8","replace")
        code=int(proc.stdout.strip())
        empty=bool(re.search(r"Ran 0 tests?\b|(?:^|\s)tests 0\b",output))
        return dict(code=code,command=value,output=output,seconds=round(time.monotonic()-now,2),
                    status="未发现测试" if empty and code in (0,5) else "退出码 "+str(code) if code else "命令成功")
