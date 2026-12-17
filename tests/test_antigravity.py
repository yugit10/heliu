import json
import io
import subprocess
import sys
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch,MagicMock

import agy_usage as ag
import providers
from app import create_app
from workflow import ROLES


SID="12345678-1234-1234-1234-123456789abc"
MODEL="gemini-test-medium"


def update(used,size=10000,sid=SID):
    return dict(method="session/update",params=dict(sessionId=sid,
        update=dict(sessionUpdate="usage_update",used=used,size=size)))


class Usage(unittest.TestCase):
    def test_only_public_summary_is_emitted(self):
        output=[]
        stream=providers.PublicSummary(lambda *a:output.append(a))
        stream.add('{"approach":"检查')
        self.assertFalse(output)
        stream.add('范围","edits":[')
        self.assertEqual(output,[("思路摘要已返回","检查范围")])
        stream.add('{"approach":"其他内容"}')
        self.assertEqual(len(output),1)

    def test_cli_activity_before_exit_and_usage_after_exit(self):
        spawn=subprocess.Popen
        for k in ("codex","agy"):
            with tempfile.TemporaryDirectory() as folder:
                observed=[]
                def report(note):
                    observed.append(note)
                    if len(observed)>1:(Path(folder)/"seen").touch()
                def stub(args,**kwargs):
                    if k=="agy":self.assertIn("stream-json",args)
                    events=([dict(type="turn.started"),dict(type="turn.completed",usage=dict(input_tokens=7))]
                            if k=="codex" else [dict(event="init"),dict(event="result",result=dict(
                                response="ok",usage=dict(input_tokens=7),status="SUCCESS"))])
                    script="""import sys,time,pathlib
if %r:assert sys.stdin.read()=='demo'
print(%r,flush=True)
for _ in range(300):
    if pathlib.Path('seen').exists():break
    time.sleep(.01)
else:sys.exit(31)
pathlib.Path('answer.txt').write_text('ok')
print(%r,flush=True)"""%(k=="codex",json.dumps(events[0]),json.dumps(events[1]))
                    return spawn([sys.executable,"-c",script],**kwargs)
                role=dict(provider=k,profile=dict(model=MODEL),_usage={},_report=report)
                with patch("providers.shutil.which",return_value="codex.exe"),patch("providers.agy_path",return_value="agy.exe"), \
                        patch("providers.subprocess.Popen",side_effect=stub):
                    self.assertEqual(providers.run_cli(role,"demo",threading.Event(),folder),"ok")
                self.assertEqual(role["_usage"]["prompt_tokens"],7)

    def test_events_filter_private_data_and_keep_result(self):
        for name,items in [
            ("agy",[dict(event="init"),dict(event="step_update",step_update=dict(step_type="agent_response",text_delta="private")),
                    dict(event="result",result=dict(status="SUCCESS",response="ok"))]),
            ("codex",[dict(type="turn.started"),dict(type="item.completed",item=dict(type="reasoning",text="private")),
                      dict(type="turn.completed",usage=dict(input_tokens=7))])]:
            notes=[]
            buf=bytearray()
            providers.stream_events(io.BytesIO(b"\n".join(json.dumps(o).encode() for o in items)),name,notes.append,buf)
            self.assertEqual(len(notes),2)
            self.assertNotIn("private",str(notes)+str(buf))
            if name=="agy":self.assertEqual(ag.parse_result(buf,MODEL,{}),"ok")
            else:self.assertEqual(providers.read_usage(buf)["prompt_tokens"],7)
        notes=[]
        packet=providers.deepseek_stream(io.BytesIO(
            b'data: {"choices":[{"delta":{"reasoning_content":"private"}}]}\n'
            b'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\n'
            b'data: {"usage":{"prompt_tokens":7},"choices":[]}\ndata: [DONE]\n'),notes.append,None)
        self.assertNotIn("private",str(packet)+str(notes))
        self.assertEqual(packet["usage"]["prompt_tokens"],7)
        self.assertEqual(packet["choices"][0]["message"]["content"],"ok")

    def test_eof_is_not_quota(self):
        raw=json.dumps(dict(status="ERROR",error="Eligibility check failed: Post https://invalid.local/private EOF"))
        with self.assertRaisesRegex(ValueError,"资格检查.*EOF") as caught:ag.parse_result(raw,MODEL,{})
        self.assertNotIn("private",str(caught.exception))
        self.assertNotIn("额度",str(caught.exception))

    def test_model_refresh_keeps_last_good_list(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(providers,"DATA",Path(tmp)), \
                patch("providers.agy_path",return_value="agy.exe"),patch("providers.subprocess.run") as run:
            run.return_value.stdout=("gemini-next-xhigh\tGemini Next\n  claude-demo-medium\tClaude\n"
                                     "gemini-next-xhigh\tDuplicate\nother\nclaude-demo-high")
            first=providers.refresh_google()
            self.assertEqual(first["ids"],["gemini-next-xhigh","claude-demo-medium","claude-demo-high"])
            self.assertEqual(run.call_args.args[0],["agy.exe","models"])
            self.assertEqual(run.call_count,1)
            self.assertEqual(providers.catalog()["claude"]["model"],"claude-demo-medium")
            run.return_value.stdout="network error"
            with self.assertRaises(ValueError):providers.refresh_google()
            self.assertEqual(providers.google_info(),first)
            run.return_value.stdout="gemini-new-medium\tNew"
            providers.refresh_google()
            self.assertFalse(providers.catalog()["claude"]["ready"])
            with self.assertRaises(ValueError):
                providers.profiles({"claude":{"model":"claude-demo-high"}})

    def test_generation_cli(self):
        for family,model in (("agy",MODEL),("claude","claude-test")):
            usage={}
            proc=MagicMock(returncode=0)
            proc.poll.return_value=0
            proc.communicate.return_value=(json.dumps(dict(status="SUCCESS",conversation_id=SID,response="正文",
                usage=dict(input_tokens=810,output_tokens=77,thinking_tokens=13,cache_read_tokens=640,total_tokens=887))).encode(),b"")
            with patch("providers.agy_path",return_value="agy.exe"), \
                    patch("providers.catalog",return_value={family:dict(model=model)}), \
                    patch("providers.subprocess.Popen",return_value=proc) as launch:
                answer=providers.run_cli(dict(provider=family,_usage=usage),"离线任务",threading.Event(),".")
                launch.assert_called_once()
                args=launch.call_args.args[0]
                self.assertEqual(args[args.index("--output-format")+1],"json")
                self.assertIn("--disable-slash-commands",args)
            self.assertEqual(answer,"正文")
            self.assertEqual(usage,dict(model=model,_session=SID,prompt_tokens=810,completion_tokens=77,
                                       thinking_tokens=13,cached_tokens=640))

    def test_sparse_or_invalid(self):
        target={}
        ag.parse_result(b'{"status":"SUCCESS","response":"ok","usage":{"input_tokens":true,"cache_read_tokens":-5}}',MODEL,target)
        self.assertEqual(target,dict(model=MODEL))
        target={}
        ag.parse_result(b'{"status":"SUCCESS","response":"ok","usage":{"input_tokens":72,"cache_read_tokens":0}}',MODEL,target)
        self.assertEqual(target["cached_tokens"],0)
        self.assertNotIn("completion_tokens",target)
        with self.assertRaisesRegex(ValueError,"上下文超限"):
            ag.parse_result(b'{"status":"ERROR","error":"maximum context length"}',MODEL,{})
        with self.assertRaises(ValueError):ag.parse_result(b"malformed",MODEL,{})

    def test_acp_session_scope(self):
        sent=[]
        hello=dict(id=1,result=dict(agentCapabilities=dict(loadSession=True)))
        loaded=dict(id=2,result=dict(models=dict(currentModelId=MODEL)))
        def read(*events):
            return ag.read_session(lambda n,method,params:sent.append(method),events,SID,MODEL,".")
        self.assertEqual(read(hello,loaded,update(20,sid="other"),update(150)),dict(window_size=10000,window_used=150))
        self.assertEqual(sent,["initialize","session/load"])
        self.assertEqual(read(hello,update(0),loaded)["window_used"],0)
        self.assertEqual(read(hello,loaded,update(False)),dict(window_size=10000))
        self.assertEqual(read(hello,loaded,update(10,0)),{})
        self.assertEqual(read(hello,dict(id=2,error={}),update(50)),{})
        self.assertEqual(read(hello,dict(id=2,result=dict(models=dict(currentModelId="other"))),update(12)),{})
        changed=dict(id=2,result=dict(models=dict(currentModelId="default",availableModels=[dict(modelId=MODEL)])))
        self.assertEqual(read(hello,changed,update(10),dict(id=3,result={}),update(80))["window_used"],80)
        self.assertNotIn("session/prompt",sent)

    def test_background_does_not_block_or_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            ready=threading.Event()
            def snapshot(*args):
                ready.wait(4)
                return dict(window_size=65536,window_used=8192)
            def call(role,*args):
                role["_usage"].update(_session=SID,model=MODEL,prompt_tokens=100,completion_tokens=40,cached_tokens=0)
                return "result"
            with patch("providers.catalog",return_value={k:dict(ready=k=="agy") for k in ("agy","codex","deepseek","claude")}),patch("agy_usage.window",side_effect=snapshot) as probe:
                application=create_app(Path(folder)/"test.db",call)
                c=application.test_client()
                obj=dict(goal="虚构场景",roles={k:dict(r,provider="agy") for k,r in ROLES.items()},
                         settings=dict(limits=dict(codex=0,agy=2,deepseek=0,claude=0)),size="quick")
                result=c.post("/api/runs",json=obj)
                self.assertEqual(result.status_code,201,result.json)
                url="/api/runs/"+result.json["id"]
                def wait(test):
                    for _ in range(200):
                        data=c.get(url).json
                        if test(data):return data
                        time.sleep(.01)
                    self.fail("timeout")
                try:
                    initial=wait(lambda r:r["status"]=="done")
                    self.assertTrue(initial["contextPending"])
                    self.assertNotIn(SID,json.dumps(initial))
                finally:
                    ready.set()
                final=wait(lambda r:not r["contextPending"])
                probe.assert_called_once()
                self.assertEqual(len(final["routing"]["attempts"]),1)
                saved=final["routing"]["attempts"][0]["usage"]
                self.assertEqual(saved,final["steps"]["final"]["usage"])
                self.assertEqual(saved["window_used"],8192)
                self.assertEqual(saved["cached_tokens"],0)
                self.assertNotIn(SID,json.dumps(final))
