import io
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app
from engine import Engine
from workflow import ROLES
import providers


class TestTeam(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "tasks.sqlite"
        self.calls = []
        self.invoke = lambda prompt, stop: "答复"
        self.app = create_app(self.db, self.call)
        self.client = self.app.test_client()
        self.engine = self.app.extensions["engine"]
        mock = patch("providers.shutil.which", return_value="test-provider")
        mock.start()
        self.addCleanup(mock.stop)

    def call(self, role, prompt, stop):
        self.calls.append(prompt)
        return self.invoke(prompt, stop)

    def start(self, provider="codex"):
        roles = {k: dict(v, provider=provider) for k, v in ROLES.items()}
        self.rid = self.engine.start("离线测试", roles)["id"]
        return self.rid

    def finish(self):
        for _ in range(300):
            run = self.engine.get(self.rid)
            if run["status"] != "running":
                return run
            time.sleep(0.01)
        self.fail("timeout")

    def test_parallel_and_review(self):
        barrier = threading.Barrier(2, timeout=2)
        def answer(prompt, stop):
            stage = prompt.split("「")[1].split("」")[0]
            if stage.startswith(("执行", "审阅")):
                barrier.wait()
            return stage + " 独立结果"
        self.invoke = answer
        self.start()
        r = self.finish()
        self.assertEqual(r["status"], "done")
        self.assertEqual(len(self.calls), 6)
        for prompt in self.calls[3:]:
            self.assertIn("执行任务 A 独立结果", prompt)
            self.assertIn("执行任务 B 独立结果", prompt)
        for key in ("review_a", "review_b"):
            self.assertIn(r["steps"][key]["output"], self.calls[-1])
        self.assertEqual(Engine(self.db, None).get(self.rid), r)

    def test_retry_only_failed_branch(self):
        self.invoke = lambda p, _: "" if "「执行任务 B」" in p else "通过"
        self.start()
        self.assertEqual(self.finish()["status"], "failed")
        self.assertEqual(self.engine.history()[0]["attention"], "failed")
        self.invoke = lambda *_: "完成"
        self.engine.resume(self.rid)
        self.assertEqual(self.finish()["status"], "done")
        self.assertEqual(len(self.calls), 7)

    def test_reroute_manual(self):
        self.invoke = lambda *_: ""
        rid = self.start()
        self.finish()
        r = self.engine.reroute(rid,"plan","manual")
        self.assertEqual(r["steps"]["plan"]["status"], "waiting")
        self.assertEqual(self.engine.history()[0]["attention"], "waiting")
        self.invoke = lambda *_: "已处理"
        self.engine.submit(rid, "plan", "手动分工")
        self.assertEqual(self.finish()["status"], "done")
        self.assertIn("手动分工", self.calls[-1])

    def test_stop_and_resume(self):
        entered = threading.Event()
        def block(p, stop):
            entered.set()
            stop.wait(2)
            return "过期答复"
        self.invoke = block
        rid = self.start()
        self.assertTrue(entered.wait(1))
        self.engine.cancel(rid)
        self.invoke = lambda *_: "重新生成"
        self.engine.resume(rid)
        r = self.finish()
        self.assertEqual(r["steps"]["plan"]["output"], "重新生成")
        self.engine.delete(rid)
        self.assertFalse(self.engine.history())

    def test_manual_workflow(self):
        rid = self.start("manual")
        for step in self.engine.get(rid)["steps"]:
            url = f"/api/runs/{rid}"
            self.assertEqual(self.client.get(url+"/prompt/"+step).status_code, 200)
            for status in [200, 400]:
                self.assertEqual(self.client.post(url+"/submit", json=dict(key=step, output="输入")).status_code,status)
        self.assertEqual(self.finish()["status"], "done")
        self.assertFalse(self.calls)

    def test_session_and_input(self):
        self.assertEqual(self.client.get("/api/setup",headers={"Host":"evil.invalid"}).status_code,403)
        self.assertEqual(self.client.post("/api/runs",json={},headers={"Origin":"https://example.com"}).status_code,403)
        self.assertEqual(self.client.post("/api/runs",json={"goal":""}).status_code,400)
        with patch.dict("os.environ", HELIU_SESSION="test"):
            c = create_app(self.db, self.call).test_client()
            self.assertEqual(c.get("/").status_code,403)
            c.set_cookie("heliu","test")
            self.assertEqual(c.get("/api/setup").status_code,200)

    def test_api_credential_is_not_returned(self):
        secret = "local-dummy-test-secret"
        self.addCleanup(providers.set_key, "")
        r = self.client.post("/api/key", json=dict(key=secret))
        self.assertNotIn(secret,r.get_data(as_text=True))
        self.assertNotIn(secret,self.client.get("/api/setup").get_data(as_text=True))
        with patch("providers.urllib.request.build_opener") as opener:
            opener.return_value.open.return_value = io.BytesIO(json.dumps(dict(
                choices=[dict(finish_reason="stop",message=dict(content="结果"))])).encode())
            self.assertEqual(providers.deepseek("问题"),"结果")
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url,"https://api.deepseek.com/chat/completions")
            self.assertEqual(request.headers["Authorization"],"Bearer "+secret)

    def test_service_restart(self):
        rid = self.start("manual")
        r = self.engine.get(rid)
        r["status"] = r["steps"]["plan"]["status"] = "running"
        self.engine.save(r)
        recovered = Engine(self.db,self.call)
        self.assertEqual(recovered.get(rid)["status"],"stopped")
        self.assertEqual(recovered.resume(rid)["status"],"waiting")


if __name__ == "__main__":
    unittest.main()
