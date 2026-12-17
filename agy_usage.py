"""Read usage from the same headless invocation and its own ACP session."""
import json
import os
import re
import subprocess
import tempfile
import threading

from contextpack import overflow

# Cap concurrent metadata processes separately from generation slots.
_PROBES=threading.BoundedSemaphore(1)
_SESSION=re.compile(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}")


def count(value):
    return type(value) is int and 0<=value<=2**53-1


def failure(detail):
    text=str(detail).lower()
    if overflow(text):return "反重力上下文超限，请缩短输入。"
    if any(t in text for t in ("rate limit","quota exceeded","quota exhausted","usage limit","resource_exhausted","http 429")):
        return "反重力用量受限，请稍后重试。"
    if any(t in text for t in ("eof","connection reset","connection refused","tls handshake","timed out","timeout","deadline exceeded","no such host","network is unreachable")):
        where="资格检查" if "eligibility" in text else "加载型号" if "loadcodeassist" in text else "请求"
        return "反重力"+where+("时连接提前断开（EOF）" if "eof" in text else "遇到网络异常")+"，请检查网络或代理后刷新模型。"
    if any(t in text for t in ("unauthorized","not logged in","unauthenticated","login required","401")):
        return "反重力登录失效，请重新登录后刷新模型。"
    if "model" in text and any(t in text for t in ("unrecognized","not recognized","not found","unsupported")):
        return "反重力未识别所选型号，请刷新模型后核对。"
    if "eligibility" in text:return "反重力账户资格检查失败，请检查登录和订阅状态。"
    return "反重力未交付结果，渠道未提供可识别的原因。"


def parse_result(data,model,usage,failed=False):
    try:
        result=json.loads(data)
    except (ValueError,UnicodeError):
        raise ValueError("反重力没有返回有效的 JSON 结果，请检查 CLI 版本。") from None
    if not isinstance(result,dict):
        raise ValueError("反重力返回格式异常。")
    raw=result.get("usage")
    usage["model"]=model
    if isinstance(raw,dict):
        for source,key in (("input_tokens","prompt_tokens"),("output_tokens","completion_tokens"),
                           ("cache_read_tokens","cached_tokens"),("thinking_tokens","thinking_tokens")):
            value=raw.get(source)
            if count(value):usage[key]=value
        # CLI status-only commands can return an all-zero placeholder.
        if usage.get("prompt_tokens")==0:
            usage.pop("prompt_tokens")
            if not usage.get("completion_tokens"):
                usage.pop("completion_tokens",None)
                usage.pop("cached_tokens",None)
    if failed or result.get("status")!="SUCCESS":
        raise ValueError(failure(result.get("error","")))
    answer=result.get("response")
    if not isinstance(answer,str) or not answer.strip():
        raise ValueError("反重力未返回正文。")
    sid=result.get("conversation_id")
    if isinstance(sid,str) and _SESSION.fullmatch(sid):
        usage["_session"]=sid
    return answer


def read_session(send,messages,sid,model,cwd):
    """Only load the CLI-generated session. Never send a prompt or accept tool requests."""
    if not _SESSION.fullmatch(sid):return {}
    send(1,"initialize",dict(protocolVersion=1,clientCapabilities={}))
    expected=1
    snapshot={}
    for msg in messages:
        if not isinstance(msg,dict):continue
        if "method" in msg:
            if "id" in msg:return {}
            if msg["method"]!="session/update" or expected==1:continue
            params=msg.get("params") or {}
            if params.get("sessionId")!=sid:continue
            update=params.get("update") or {}
            if update.get("sessionUpdate")!="usage_update":continue
            size,used=update.get("size"),update.get("used")
            if not count(size) or size==0:continue
            snapshot={"window_size":size}
            if count(used) and used<=size:snapshot["window_used"]=used
            if expected==0:return snapshot
            continue
        if msg.get("id")!=expected:continue
        result=msg.get("result")
        if not isinstance(result,dict) or "error" in msg:return {}
        if expected==1:
            if not result.get("agentCapabilities",{}).get("loadSession"):return {}
            send(2,"session/load",dict(sessionId=sid,cwd=cwd,mcpServers=[]))
            expected=2
        elif expected==2:
            if result.get("sessionId",sid)!=sid:return {}
            models=result.get("models") or {}
            current=models.get("currentModelId")
            if current and current!=model:
                # Some CLI versions reopen the model family's default effort.
                # Restore only the original selection on this invocation's own session.
                if not any(m.get("modelId")==model for m in models.get("availableModels",[])):return {}
                snapshot={}
                send(3,"session/set_model",dict(sessionId=sid,modelId=model))
                expected=3
                continue
            expected=0
        elif expected==3:
            snapshot={}
            expected=0
        if expected==0 and snapshot:return snapshot
    return {}


def window(exe,env,sid,model):
    if not exe or not _SESSION.fullmatch(sid):return {}
    with _PROBES,tempfile.TemporaryDirectory(prefix="heliu-usage-") as folder:
        proc=subprocess.Popen([exe,"acp"],cwd=folder,env=env,stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0)
        def send(n,method,params):
            data=dict(jsonrpc="2.0",id=n,method=method,params=params)
            proc.stdin.write((json.dumps(data)+"\n").encode())
            proc.stdin.flush()
        timer=threading.Timer(40,proc.kill)
        timer.daemon=True
        timer.start()
        try:
            return read_session(send,(json.loads(line) for line in proc.stdout),sid,model,folder)
        finally:
            timer.cancel()
            try:
                proc.stdin.close()
                proc.wait(timeout=1)
            except (OSError,subprocess.TimeoutExpired):
                proc.kill()
                proc.wait(timeout=3)
            finally:
                proc.stdout.close()
