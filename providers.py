"""Local CLI adapters. User content is never interpolated into shell commands."""
import os
import json
import urllib.request
import urllib.error
from contextpack import overflow
import shutil
import subprocess
import tempfile
import threading
import time
import re
import functools
import tomllib
import credentials
import agy_usage
from pathlib import Path

HIDDEN = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
SLOTS = threading.BoundedSemaphore(3)
_key = ""
DATA = Path(__file__).resolve().parent / ".local"
KEY_PATH = DATA / "deepseek.dpapi"
_saved = False


def restore():
    global _key, _saved
    try:
        _key = credentials.load(KEY_PATH)
        _saved = bool(_key)
    except (OSError, ValueError):
        _key, _saved = "", False


def set_key(key, save=None):
    global _key, _saved
    if not isinstance(key, str) or (key and (not key.isascii() or not key.isprintable()
                                           or " " in key or not 12 <= len(key) <= 512)):
        raise ValueError("请检查密钥格式")
    if save is not None:
        credentials.store(KEY_PATH, key if save else "")
    _key, _saved = key, bool(key and save)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def secret():
    return _key or os.getenv("DEEPSEEK_API_KEY")


class PublicSummary:
    """Read only the first explicit, user-facing approach field of an engineering reply."""
    def __init__(self,report):
        self.report=report
        self.prefix=""

    def add(self,chunk):
        if self.prefix is None or not isinstance(chunk,str):return
        self.prefix+=chunk[:4096]
        start=re.match(r'^\s*(?:\x60{3}(?:json)?\s*)?\{\s*"approach"\s*:\s*"',self.prefix)
        if start:
            try:value,_=json.JSONDecoder().raw_decode(self.prefix,start.end()-1)
            except ValueError:pass
            else:
                self.prefix=None
                if value.strip():self.report("思路摘要已返回",value.strip()[:700])
                return
        if len(self.prefix)>4096:self.prefix=None


def deepseek_stream(response,report,stop):
    parts=[]
    finish=None
    usage={}
    size=0
    thinking=writing=False
    summary=PublicSummary(report)
    report("DeepSeek 已连接")
    for line in response:
        if stop and stop.is_set():raise ValueError("已停止")
        if not line.startswith(b"data:"):continue
        data=line[5:].strip()
        if data==b"[DONE]":break
        packet=json.loads(data)
        if packet.get("usage"):usage=packet["usage"]
        for choice in packet.get("choices",[]):
            delta=choice.get("delta") or {}
            if not thinking and delta.get("reasoning_content"):
                thinking=True
                report("模型正在推理")
            if delta.get("content"):
                if not writing:report("正在生成答复")
                writing=True
                size+=len(delta["content"])
                if size>200000:raise ValueError
                parts.append(delta["content"])
                summary.add(delta["content"])
            if choice.get("finish_reason"):finish=choice["finish_reason"]
    return dict(usage=usage,choices=[dict(finish_reason=finish,message=dict(content="".join(parts)))])


def deepseek(prompt, usage=None, profile=None, report=None, stop=None):
    token = secret()
    if not token:
        raise ValueError("请先在模型接入中填写 DeepSeek API 密钥")
    profile=profile or {}
    body = dict(model=profile.get("model","deepseek-flash"), messages=[dict(role="user", content=prompt)],
                max_tokens=8192, stream=bool(report))
    if report:body["stream_options"]=dict(include_usage=True)
    if profile.get("effort"):
        enabled=profile["effort"]!="none"
        body["thinking"]={"type":"enabled" if enabled else "disabled"}
        if enabled:body["reasoning_effort"]=profile["effort"]
    req = urllib.request.Request("https://api.deepseek.com/chat/completions",
                                data=json.dumps(body).encode("utf-8"),
                                headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=300) as response:
            packet = deepseek_stream(response,report,stop) if report else json.load(response)
            if usage is not None:
                usage.update({k:v for k,v in (packet.get("usage") or {}).items() if type(v) is int and v>=0})
                details=(packet.get("usage") or {}).get("prompt_tokens_details") or {}
                cached=usage.get("prompt_cache_hit_tokens",details.get("cached_tokens") if isinstance(details,dict) else None)
                if agy_usage.count(cached):usage["cached_tokens"]=cached
            content = packet["choices"][0]
            if content.get("finish_reason")=="length":
                raise OverflowError("本轮输出达到上限，请缩小交付范围。")
            if content.get("finish_reason") != "stop":
                raise ValueError
            return content["message"]["content"]
    except OverflowError:
        raise
    except urllib.error.HTTPError as e:
        if e.code in (400,413,422) and overflow(e.read(8192).decode("utf8","replace")):
            raise ValueError("DeepSeek 上下文超限，请缩短输入。") from None
        raise ValueError(f"DeepSeek API 返回 HTTP {e.code}，请检查授权、余额和用量。") from None
    except Exception:
        raise ValueError("DeepSeek API 未返回完整结果，请检查网络和任务长度。") from None


def agy_path():
    for path in [DATA / "agy.exe",
                 Path.home() / "AppData/Local/agy/bin/agy.exe"]:
        if path.is_file():
            return str(path)
    return shutil.which("agy")


def cli_env():
    env = os.environ.copy()
    for private in ("HELIU_SESSION", "DEEPSEEK_API_KEY"):
        env.pop(private, None)
    if os.name == "nt":
        from urllib.request import getproxies_registry
        for scheme, proxy in getproxies_registry().items():
            if scheme in ("http", "https"):
                env.setdefault(scheme.upper() + "_PROXY", proxy)
        env["NO_PROXY"] = env.get("NO_PROXY", "") + ",localhost,127.0.0.1"
    return env


def google_info():
    try:
        data = json.loads((DATA / "google.json").read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        return data
    except (ValueError, OSError):
        return {}


_models_lock=threading.Lock()


def refresh_google():
    with _models_lock:
        return _refresh_google()


def _refresh_google():
    exe = agy_path()
    if not exe:
        raise ValueError("未安装反重力 CLI")
    def query(*args):
        return subprocess.run([exe, *args], capture_output=True, encoding="utf-8",
            errors="replace", timeout=35, check=True, creationflags=HIDDEN,
            env=cli_env(), cwd=DATA).stdout
    try:
        listing = query("models")
        ids=list(dict.fromkeys(re.findall(r"^[ \t]*((?:gemini|claude)-[a-zA-Z0-9_.-]+)(?=\s|$)",listing,re.M)))
        if not ids:
            raise ValueError
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ValueError("未能获取模型列表，请检查反重力 CLI 登录和网络。") from None
    info = dict(ids=ids, checked=time.time())
    # Quota polling is separate. A transient error must not erase the last valid catalog.
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",dir=DATA,delete=False,encoding="utf8") as f:
            tmp=Path(f.name)
            json.dump(info,f)
        tmp.replace(DATA/"google.json")
    finally:
        if tmp:tmp.unlink(missing_ok=True)
    return info


@functools.lru_cache(maxsize=3)
def codex_choices(folder,stamp):
    choices={}
    try:
        for row in json.loads((folder/"models_cache.json").read_text(encoding="utf8"))["models"]:
            slug=row.get("slug","")
            if row.get("visibility")!="list" or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,100}",slug):continue
            choices[slug]=[r["effort"] for r in row.get("supported_reasoning_levels",[])
                           if r.get("effort") in ("minimal","low","medium","high","xhigh","max","ultra")]
    except (OSError,ValueError,TypeError,KeyError,AttributeError):pass
    return choices


def model_options():
    folder=Path(os.environ.get("CODEX_HOME",Path.home()/".codex"))
    try:codex=codex_choices(folder,(folder/"models_cache.json").stat().st_mtime_ns)
    except OSError:codex={}
    ids=google_info().get("ids",[])
    result=dict(codex=codex,deepseek={m:["none","low","high","max"] for m in ("deepseek-flash","deepseek-v4-pro")})
    for k,prefix in (("agy","gemini-"),("claude","claude-")):
        result[k]={s:[] for s in ids if s.startswith(prefix) and re.fullmatch(r"[\w.-]+",s)}
    return result


def local_default():
    try:
        folder=Path(os.environ.get("CODEX_HOME",Path.home()/".codex"))
        settings=tomllib.loads((folder/"config.toml").read_text(encoding="utf8"))
        m=settings.get("model")
        e=settings.get("model_reasoning_effort","")
        options=model_options()["codex"]
        if m in options:return dict(model=m,effort=e if e in options[m] else "")
    except (OSError,ValueError,TypeError):pass
    return {}


def profiles(value):
    if not isinstance(value,dict):raise ValueError("请核对型号设置")
    if not value:return {}
    options=model_options()
    result={}
    for k,row in value.items():
        if k not in options or not isinstance(row,dict):raise ValueError("渠道设置错误")
        m,e=row.get("model",""),row.get("effort","")
        if not m and not e:continue
        if not isinstance(m,str) or m not in options[k] or e not in ["",*options[k][m]]:
            raise ValueError("型号或思考强度不可用，请刷新列表并重新选择")
        result[k]=dict(model=m,effort=e)
    return result


def catalog():
    info = google_info()
    ids = info.get("ids", [])
    gemini = next((x for x in ids if x.startswith("gemini-") and x.endswith("-medium")),
                  next((x for x in ids if x.startswith("gemini-")), None))
    if "gemini-4-hydrogen-medium" in ids:gemini="gemini-4-hydrogen-medium"
    claude = next((x for x in ids if x.startswith("claude-") and x.endswith("-medium")),
                  next((x for x in ids if x.startswith("claude-")), None))
    location = "已用 Windows 加密保存" if _saved else "当前会话" if _key else "环境变量" if os.getenv("DEEPSEEK_API_KEY") else "尚未配置"
    return {
        "codex": dict(name="Codex", ready=bool(shutil.which("codex")),
                      note="使用本机 ChatGPT 登录。可指定型号或沿用本机的型号与强度。"),
        "deepseek": dict(name="DeepSeek API", ready=bool(_key or os.getenv("DEEPSEEK_API_KEY")), saved=_saved,
                         note=f"直连官方 API，默认 Flash，可选 Pro，按实际用量付费。密钥状态 · {location}。"),
        "agy": dict(name="Gemini", ready=bool(agy_path() and gemini), model=gemini,
                    note=gemini or "请刷新反重力模型列表。"),
        "claude": dict(name="Claude", ready=bool(agy_path() and claude), model=claude,
                       note=claude or "反重力 CLI 暂未提供 Claude，不会占用额度。"),
    }


def terminate(proc):
    if proc.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, creationflags=HIDDEN)
        else:
            proc.kill()
    proc.communicate()


def invoke(role, prompt, stop):
    while not SLOTS.acquire(timeout=0.2):
        if stop.is_set():
            return ""
    try:
        if stop.is_set():
            return ""
        if role["provider"] == "deepseek":
            if not role.get("profile") and "_usage" not in role:return deepseek(prompt)
            return deepseek(prompt,role.get("_usage"),role.get("profile"),role.get("_report"),stop)
        with tempfile.TemporaryDirectory(prefix="confluence-") as work:
            return run_cli(role, prompt, stop, work)
    finally:
        SLOTS.release()


def read_usage(data):
    for line in reversed(data.splitlines()):
        try:
            event=json.loads(line)
        except (ValueError,UnicodeError):
            continue
        if not isinstance(event,dict) or event.get("type")!="turn.completed":continue
        usage=event.get("usage")
        if not isinstance(usage,dict):continue
        keys={"input_tokens":"prompt_tokens","output_tokens":"completion_tokens","cached_input_tokens":"cached_tokens"}
        result={name:usage[k] for k,name in keys.items() if agy_usage.count(usage.get(k))}
        size=usage.get("model_context_window",event.get("model_context_window"))
        if agy_usage.count(size) and size:result["window_size"]=size
        return result
    return {}


def stream_events(pipe,provider,report,buffer):
    """Keep the terminal envelope and whitelisted activity only. Never log raw deltas."""
    codex=provider=="codex"
    summary=PublicSummary(report)
    labels={"command_execution":"运行命令","file_change":"处理文件变更","mcp_tool_call":"调用工具",
            "web_search":"检索资料","todo_list":"更新计划","reasoning":"模型推理","agent_message":"生成答复"}
    with pipe:
        for line in pipe:
            try:event=json.loads(line)
            except (ValueError,UnicodeError):continue
            if not isinstance(event,dict):continue
            if codex:
                kind=event.get("type")
                if kind=="turn.started":report("Codex 已开始处理")
                elif kind=="turn.completed":buffer[:]=line
                elif kind in ("item.started","item.completed","item.updated"):
                    item=event.get("item")
                    label=labels.get(str(item.get("type"))) if isinstance(item,dict) else None
                    if label:report(label+("完成" if kind=="item.completed" else "中"))
                    if label=="生成答复" and kind=="item.completed":summary.add(item.get("text"))
            elif event.get("event")=="init":report("反重力会话已建立")
            elif event.get("event")=="step_update":
                step=event.get("step_update")
                if not isinstance(step,dict):continue
                label={"user_input":"已接收输入","agent_response":"生成答复","run_command":"运行命令",
                       "tool_call":"调用工具","thinking":"模型推理","view_file":"查看文件",
                       "write_to_file":"写入隔离文件","search_web":"检索资料"}.get(str(step.get("step_type")))
                if label:report(label if label=="已接收输入" else label+("完成" if step.get("state")=="DONE" else "中"))
                if step.get("step_type")=="agent_response":summary.add(step.get("text_delta"))
            elif event.get("event")=="result" and isinstance(event.get("result"),dict):
                buffer[:]=json.dumps(event["result"],ensure_ascii=False).encode()
            elif "status" in event:buffer[:]=line


def run_cli(role, prompt, stop, work):
    provider = role["provider"]
    if provider not in ("codex", "claude", "agy"):
        raise ValueError("未知模型接入方式")
    exe = agy_path() if provider != "codex" else shutil.which(provider)
    if not exe:
        raise ValueError(f"找不到 {provider}，请检查安装和 PATH。")
    result = Path(work) / "answer.txt"
    args = [exe, "exec", "--json", "--skip-git-repo-check", "--ephemeral", "--ignore-user-config",
            "--sandbox", "read-only", "--color", "never", "-o", "answer.txt", "-"]
    profile=role.get("profile") or {}
    report=role.get("_report")
    if provider=="codex" and profile.get("model"):
        flags=["--model",profile["model"]]
        if profile.get("effort"):flags+=["-c","model_reasoning_effort="+json.dumps(profile["effort"])]
        args[2:2]=flags
    if provider in ("agy", "claude"):
        model = profile.get("model") or catalog()[provider].get("model")
        if not model:
            raise ValueError("反重力当前不提供该模型")
        if os.name == "nt" and (not exe.lower().endswith(".exe") or
                                len(subprocess.list2cmdline([prompt]).encode("utf-16-le")) > 62000):
            raise ValueError("需要 agy.exe 且指令不超过约 3 万字。请缩短输入。")
        args = [exe, "--model", model, "--mode", "plan", "--disable-slash-commands", "--output-format",
                "stream-json" if report else "json", "-p", prompt]
    env = cli_env()
    proc = subprocess.Popen(args, cwd=work, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, creationflags=HIDDEN, env=env)
    data = prompt.encode("utf-8") if provider == "codex" else b""
    deadline = time.monotonic() + 600
    reader=None
    try:
        if report:
            report("已启动本机 CLI")
            buffer=bytearray()
            # communicate still owns stdin/stderr, including timeout and cancellation.
            pipe,proc.stdout=proc.stdout,None
            reader=threading.Thread(target=stream_events,args=(pipe,provider,report,buffer),daemon=True)
            reader.start()
        while not stop.is_set():
            try:
                out, err = proc.communicate(data, timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                data = None
                if time.monotonic() > deadline:
                    raise TimeoutError("单步超过 10 分钟，请稍后继续。")
        else:
            return ""
        if reader:
            reader.join(5)
            if reader.is_alive():raise ValueError("渠道输出尚未结束，无法确认交付")
            out=bytes(buffer)
        if proc.returncode != 0 or (provider == "codex" and not result.exists()):
            detail = err.decode("utf-8", errors="replace").lower()
            if overflow(detail) or (provider=="codex" and overflow(out[-4096:].decode("utf8","ignore"))):
                raise ValueError(f"{provider} 上下文超限，请缩短输入。")
            if provider!="codex" and any(code in detail for code in ("quota exceeded","resource_exhausted","rate limit","usage limit","quota exhausted")):
                raise ValueError("反重力用量受限，请稍后重试。")
            if provider!="codex" and out.strip().startswith(b"{"):
                return agy_usage.parse_result(out,model,role.get("_usage",{}),failed=True)
            if provider!="codex" and detail:raise ValueError(agy_usage.failure(detail))
            if "rate limit" in detail or "usage limit" in detail:
                raise ValueError(f"{provider} 用量受限，请稍后重试。")
            if any(s in detail for s in ("unauthorized", "sign in", "authentication", "login", "401")):
                raise ValueError(f"请检查 {provider} 的本机登录或授权后继续。")
            raise ValueError(f"{provider} 未交付结果（退出码 {proc.returncode}），请检查登录、网络及 CLI 版本。")
        if provider != "codex":
            return agy_usage.parse_result(out,model,role.get("_usage",{}))
        if "_usage" in role:role["_usage"].update(read_usage(out))
        return result.read_text(encoding="utf-8-sig")
    finally:
        if proc.poll() is None:
            terminate(proc)
