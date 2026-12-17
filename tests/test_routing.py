import io
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from collections import Counter
from unittest.mock import patch

from app import create_app
from workflow import ROLES, new_steps
import credentials
import providers
import routing
import quotas

TEAM = {k: dict(item, provider="codex") for k,item in ROLES.items()}
OPTIONS = {k: dict(ready=True) for k in routing.LIMITS}


class TestRouting(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "test.sqlite"
        mock = patch("providers.catalog", return_value=OPTIONS)
        mock.start()
        self.addCleanup(mock.stop)

    def run_task(self, invoke, settings=None):
        c = create_app(self.db, invoke).test_client()
        body = dict(roles=TEAM,goal="虚构场景",size="full",settings=settings or {"mode":"通用"})
        preview = c.post("/api/preview",json=body).json
        self.assertIn("plan", preview)
        r = c.post("/api/runs", json=dict(body,plan=preview["plan"]))
        self.assertEqual(r.status_code,201)
        for _ in range(400):
            status = c.get("/api/runs/"+r.json["id"]).json
            if status["status"] != "running":
                return status
            time.sleep(.01)
        self.fail("timeout")

    def test_all_automatic_and_budget(self):
        r = self.run_task(lambda role, prompt, stop: "完成")
        self.assertEqual(r["status"], "done")
        self.assertEqual(Counter(s["provider"] for s in r["steps"].values()),
                         Counter(codex=2,deepseek=2,agy=2))
        self.assertEqual(len(r["routing"]["attempts"]),6)

    def test_fallback_replans_without_manual_or_claude(self):
        def invoke(role,*args):
            if role["provider"] == "deepseek":
                raise ValueError("模拟 API 失败")
            return "成果"
        r = self.run_task(invoke)
        self.assertEqual(r["status"],"done")
        self.assertEqual(len(r["routing"]["attempts"]),7)
        self.assertEqual(r["steps"]["work_a"]["previous"][0]["provider"],"deepseek")
        self.assertNotIn("claude",r["routing"]["allowed"])
        self.assertNotEqual(r["steps"]["work_a"]["provider"], r["steps"]["review_b"]["provider"])
        self.assertNotEqual(r["steps"]["work_b"]["provider"], r["steps"]["review_a"]["provider"])

    def test_fail_closed_at_budget(self):
        r=self.run_task(lambda role,*_: "" if role["provider"]=="agy" else "成果",
                        dict(total=6,limits=dict(agy=2,codex=2,deepseek=2,claude=0)))
        self.assertEqual(r["status"],"failed")
        self.assertEqual(sum(a["provider"]=="agy" for a in r["routing"]["attempts"]),1)
        self.assertTrue(all(s["status"]!="waiting" for s in r["steps"].values()))

    def test_important_review_is_opt_in_and_limited(self):
        for important,enabled,count in [(False,1,0),(True,0,0),(True,1,1)]:
            p=routing.prepare("研究",TEAM,dict(limits=dict(claude=enabled)),OPTIONS,important)
            assigned=routing.allocate(p,new_steps())
            self.assertEqual(list(assigned.values()).count("claude"),count)
            if count:
                self.assertEqual(assigned["review_a"],"claude")

    def test_disabled_caps_and_classification(self):
        for goal,label in [("编写 Python 代码","开发"),("润色文案","写作"),("课程评估","通用")]:
            p=routing.prepare(goal,TEAM,dict(limits=dict(deepseek=0)),OPTIONS)
            self.assertEqual(p["group"], label)
            self.assertNotIn("deepseek",routing.allocate(p,new_steps()).values())
        with self.assertRaises(ValueError):
            routing.policy(dict(limits=dict(claude=2)))

    def test_actual_api_dispatch_not_cli(self):
        with patch("providers.deepseek",return_value="直连") as ds, patch("providers.run_cli") as cli:
            self.assertEqual(providers.invoke({"provider":"deepseek"},"材料",threading.Event()),"直连")
            ds.assert_called_once_with("材料")
            cli.assert_not_called()

    def test_mock_balance_and_zero_credit(self):
        data=dict(is_available=False,balance_infos=[dict(currency="CNY",total_balance="0.00",
                                                        granted_balance="0.00",topped_up_balance="0.00")])
        with patch("providers.secret",return_value="test"),patch("urllib.request.build_opener") as mock:
            mock.return_value.open.return_value=io.BytesIO(json.dumps(data).encode())
            q=quotas.Quotas()
            self.assertFalse(q.read("deepseek")["available"])
            with patch("providers.catalog", side_effect=lambda:{k:v.copy() for k,v in OPTIONS.items()}):
                self.assertFalse(q.options()["deepseek"]["ready"])
            self.assertEqual(mock.return_value.open.call_args.args[0].full_url,
                             "https://api.deepseek.com/user/balance")

    @unittest.skipUnless(providers.os.name=="nt","Windows only")
    def test_local_encryption(self):
        path=Path(self.tmp.name)/"sample.dpapi"
        dummy="never-store-plain-text"
        credentials.store(path,dummy)
        self.assertNotIn(dummy.encode(),path.read_bytes())
        self.assertEqual(credentials.load(path),dummy)
        credentials.store(path,"")
        self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
