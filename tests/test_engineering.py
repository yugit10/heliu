import io
import json
import os
import shutil
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import MagicMock,patch

import budget
import isolated
import providers
from app import create_app


def mock_index(root,workspace):
    folder=root/"sessions"
    folder.mkdir(exist_ok=True)
    sid="a"*32
    path=folder/("rollout-offline-"+sid+".jsonl")
    conn=sqlite3.connect(root/"state_5.sqlite")
    conn.execute("create table threads(id,cwd,title,updated_at,rollout_path)")
    conn.execute("insert into threads values(?,?,?,?,?)",(sid,str(workspace),"虚构项目",10,str(path)))
    conn.commit()
    conn.close()
    rows=[dict(type="session_meta",payload=dict(id=sid,cwd=str(workspace)))]
    for role,text,phase in [("user","完善单元测试",None),("assistant","已完成第一轮修订","final_answer"),
            ("assistant","不要导入进度","commentary"),("developer","内部消息",None),
            ("user","<environment_context>忽略</environment_context>",None),
            ("user","password = 'ignore-for-testing'",None)]:
        rows.append(dict(type="response_item",payload=dict(type="message",role=role,phase=phase,
                    content=[dict(type="input_text" if role=="user" else "output_text",text=text)])))
    path.write_text("\n".join(json.dumps(r) for r in rows),encoding="utf8")
    return path


class Migration(unittest.TestCase):
    def test_preview_is_read_only_then_commit(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,CODEX_HOME=folder):
            root=Path(folder)
            workspace=root/"workspace"
            workspace.mkdir()
            path=mock_index(root,workspace)
            c=create_app(root/"app.db").test_client()
            rows=c.post("/api/code/sessions",json={}).json
            self.assertNotIn("path",rows[0])
            ids=[rows[0]["id"]]
            draft=c.post("/api/code/extract",json=dict(ids=ids)).json
            self.assertEqual([x["text"] for x in draft["messages"]],["完善单元测试","已完成第一轮修订"])
            self.assertEqual(c.get("/api/projects").json,[])
            obj=dict(ids=ids,root=str(workspace),book=draft["sections"])
            self.assertEqual(c.post("/api/code/import",json=obj).status_code,400)
            obj["confirm"]=True
            p=c.post("/api/code/import",json=obj).json
            self.assertEqual(p["book"]["目标"],"完善单元测试")
            self.assertEqual(c.post("/api/code/import",json=obj).status_code,400)
            path.write_text('{"type":"session_meta","payload":{"id":"bad","cwd":"."}}')
            self.assertEqual(c.post("/api/code/extract",json=dict(ids=ids)).status_code,400)

    def test_model_validation_and_args(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,CODEX_HOME=folder):
            path=Path(folder)
            (path/"models_cache.json").write_text(json.dumps(dict(models=[dict(slug="test-model",
                visibility="list",supported_reasoning_levels=[dict(effort="high")])])))
            profile=dict(model="test-model",effort="high")
            self.assertEqual(providers.profiles({"codex":profile})["codex"],profile)
            with self.assertRaises(ValueError):providers.profiles({"codex":dict(model="test-model",effort="ultra")})
            (path/"answer.txt").write_text("ok")
            proc=MagicMock(returncode=0)
            proc.communicate.return_value=(b"",b"")
            proc.poll.return_value=0
            with patch("providers.shutil.which",return_value="codex.exe"),patch("providers.subprocess.Popen",return_value=proc) as launch:
                providers.run_cli(dict(provider="codex",profile=profile),"demo",threading.Event(),path)
                args=launch.call_args.args[0]
                self.assertEqual(args[args.index("--model")+1],"test-model")
                self.assertIn('model_reasoning_effort="high"',args)
                self.assertIn("--ignore-user-config",args)

    def test_pro_pricing_and_effort(self):
        self.assertGreater(budget.reserve_amount("demo","deepseek-v4-pro"),budget.reserve_amount("demo"))
        self.assertEqual(budget.estimate(dict(billingModel="deepseek-v4-pro",prompt_tokens=2,completion_tokens=1)),45)
        with patch("providers.secret",return_value="mock"),patch("providers.urllib.request.build_opener") as opener:
            opener.return_value.open.return_value=io.BytesIO(json.dumps(dict(choices=[
                dict(finish_reason="stop",message=dict(content="ok"))])).encode())
            providers.deepseek("test",{},dict(model="deepseek-v4-pro",effort="max"))
            body=json.loads(opener.return_value.open.call_args.args[0].data)
            self.assertEqual((body["model"],body["reasoning_effort"]),("deepseek-v4-pro","max"))


@unittest.skipUnless(os.name=="nt" and (isolated.APP/"Runner.exe").exists(),"build desktop first")
class WindowsValidation(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node.exe"),"Node required")
    def test_node_discovery(self):
        result=isolated.run({"unit.test.js":b"const test=require('node:test');test('demo',()=>{})"},
                            isolated.PRESETS["node"])
        self.assertEqual(result["code"],0,result)
        self.assertIn("demo",result["output"])

    def test_exec_is_disposable(self):
        with tempfile.TemporaryDirectory() as folder:
            sentinel=Path(folder)/"original.txt"
            sentinel.write_text("untouched")
            script=f"""from pathlib import Path
import os
assert 'DEEPSEEK_API_KEY' not in os.environ
Path('copy.txt').write_text('local change')
try:
    Path({str(sentinel)!r}).write_text('changed')
except PermissionError:
    print('blocked')
"""
            result=isolated.run({"check.py":script.encode()},"python check.py")
            self.assertEqual(sentinel.read_text(),"untouched")
            self.assertEqual(result["code"],0,result)
            self.assertIn("blocked",result["output"])
            self.assertEqual(isolated.run({"a.py":b"v=1"},"python -m unittest discover")["status"],"未发现测试")
            with self.assertRaises(ValueError):isolated.run({},"cmd /c dir")

    def test_failure_and_success(self):
        files={"tests/test_value.py":b"import unittest\nfrom main import v\nclass Case(unittest.TestCase):\n def test_v(self):self.assertEqual(v,2)"}
        for val,expected in [(1,1),(2,0)]:
            files["main.py"]=f"v={val}".encode()
            result=isolated.run(files,isolated.PRESETS["tests"])
            self.assertIn("Ran 1 test",result["output"])
            self.assertEqual(result["code"],expected)
