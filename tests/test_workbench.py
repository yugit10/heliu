import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import app
from workflow import ROLES

TEAM = {k: dict(item,provider="codex") for k,item in ROLES.items()}


class GuardTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        mock=patch("providers.catalog",side_effect=lambda:{k:dict(ready=True) for k in ("deepseek","codex","agy","claude")})
        mock.start()
        self.addCleanup(mock.stop)
        self.calls=[]
        self.reply=lambda msg:"答案"
        def fake(role,msg,stop):
            self.calls.append((role["provider"],msg))
            if role["provider"]=="deepseek":
                role["_usage"].update(prompt_tokens=100,completion_tokens=100)
            return self.reply(msg)
        self.c=app.create_app(Path(folder.name)/"test.db",fake).test_client()

    def start(self,shape="quick",**settings):
        res=self.c.post("/api/runs",json=dict(goal="演示",size=shape,settings=settings,roles=TEAM))
        self.assertEqual(res.status_code,201)
        self.rid=res.json["id"]
        self.path="/api/steps/"+self.rid+"/final/"
        return self.wait()

    def wait(self):
        for _ in range(500):
            run=self.c.get("/api/runs/"+self.rid).json
            if run["status"]!="running":
                return run
            time.sleep(.01)
        self.fail("scheduler did not stop")

    def send(self,used,kind="ask",provider="codex",confirmed=True):
        return self.c.post(self.path+"continue",json=dict(used=used,kind=kind,note="示例问题",
                                                          provider=provider,confirmed=confirmed))

    def test_single_and_replay_guard(self):
        self.start()
        self.assertEqual(self.send(1,confirmed=False).status_code,400)
        self.assertEqual(self.send(1,provider="claude").status_code,400)
        self.assertEqual(self.send(1).status_code,201)
        self.wait()
        self.assertEqual(self.send(1).status_code,400)
        self.assertEqual(self.send(2).status_code,201)
        self.wait()
        self.assertIn("问：示例问题",self.calls[-1][1])
        self.reply=lambda msg:"新版"
        self.assertEqual(self.send(3,"revision").status_code,201)
        r=self.wait()
        self.assertEqual(len(self.calls),4)
        self.assertEqual(r["steps"]["final"]["output"],"答案")
        self.assertEqual(r["steps"]["final"]["extras"][-1]["output"],"新版")
        self.assertNotIn("近期追问",self.calls[-1][1])

    def test_failure_does_not_spawn_a_retry(self):
        self.start()
        self.reply=lambda msg:""
        self.send(1)
        r=self.wait()
        self.assertEqual(len(self.calls),2)
        self.assertEqual(r["status"],"done")
        self.assertEqual(r["steps"]["final"]["extras"][0]["status"],"failed")
        self.assertEqual(self.c.get('/api/report').json["models"]["codex"]["failed"],1)

    def test_reports_and_provider_limits(self):
        self.start(limits=dict(codex=0,agy=0,deepseek=2))
        self.c.post(self.path+"rate",json={"stars":5})
        self.assertEqual(self.send(1,provider="deepseek").status_code,201)
        self.wait()
        self.assertEqual(self.send(2,provider="deepseek").status_code,400)
        r=self.c.get("/api/report?days=7").json
        self.assertEqual(r["models"]["deepseek"],dict(calls=2,done=2,stars=5,rated=1))
        self.assertEqual(sum(d["estimate"] for d in r["daily"].values()),2000)
        self.assertFalse(self.c.get("/api/report?project=elsewhere").json["models"])

    def test_persistent_disagreement(self):
        self.reply=lambda msg:"【异议】"+str(len(self.calls))
        r=self.start("full")
        self.assertEqual(len(self.calls),8)
        self.assertEqual(len(r["discussion"]),1)
        self.assertEqual(r["acceptance"],"待核实")
        self.assertEqual(self.send(8).status_code,400)
        self.assertEqual(len(self.calls),8)

    def test_repeat_stops_before_second_round(self):
        self.reply=lambda msg:"【异议】同一分歧"
        r=self.start("full",rounds=2,total=12,limits=dict(codex=6,agy=6,deepseek=2))
        self.assertEqual(len(r["discussion"]),1)
        self.assertIn("重复",r["notice"])
        self.assertLess(len(self.calls),12)

    def test_absolute_limits(self):
        self.reply=lambda msg:"【异议】"+str(len(self.calls))
        r=self.start("full",rounds=2,total=12,limits=dict(codex=6,agy=6,deepseek=2))
        self.assertLessEqual(len(self.calls),12)
        self.assertEqual(len(r["discussion"]),2)
        self.assertEqual(r["status"],"done")
        for field,cap in (("rounds",3),("total",13)):
            res=self.c.post("/api/runs",json=dict(goal="示例",roles=TEAM,settings={field:cap}))
            self.assertEqual(res.status_code,400)

    def test_disable_extra_discussion(self):
        self.reply=lambda msg:"【异议】"
        r=self.start("full",rounds=0,total=6)
        self.assertEqual(r["status"],"done")
        self.assertEqual(len(self.calls),6)
        self.assertEqual(self.send(6).status_code,400)


    def test_stop_resume_does_not_reset_attempts(self):
        import threading
        started=threading.Event()
        release=threading.Event()
        def pause(msg):
            started.set()
            release.wait(3)
            return "已返回"
        self.reply=pause
        result=self.c.post("/api/runs",json=dict(goal="测试",size="full",settings=dict(total=6),roles=TEAM))
        self.rid=result.json["id"]
        self.assertTrue(started.wait(2))
        try:
            stopped=self.c.post("/api/runs/"+self.rid+"/stop",json={}).json
            self.assertEqual(stopped["routing"]["attempts"][0]["status"],"stopped")
            denied=self.c.post("/api/runs/"+self.rid+"/resume",json={})
            self.assertEqual(denied.status_code,400)
            self.assertEqual(len(self.calls),1)
        finally:
            release.set()

    def test_retry_and_revision_share_cap(self):
        def always_disagree(msg):
            if len(self.calls)==1:
                raise ValueError("模拟首次失败")
            return "【异议】仍有分歧"
        self.reply=always_disagree
        run=self.start("full",limits=dict(codex=5,agy=6,deepseek=2))
        self.assertEqual(run["status"],"done")
        self.assertEqual(run["routing"]["attempts"][0]["status"],"failed")
        self.assertEqual(len(self.calls),8)
        self.assertTrue(run["notice"])
        self.assertEqual(run["steps"]["final"]["status"],"done")

    def test_partial_change_adopt_and_export(self):
        self.start()
        self.reply=lambda _:"新"
        res=self.c.post(self.path+"continue",json=dict(confirmed=True,used=1,provider="codex",note="改写",
                                                      selection=[-1,0,1],kind="revision"))
        self.assertEqual(res.status_code,201)
        r=self.wait()
        self.assertEqual(r["steps"]["final"]["extras"][0]["output"],"新案")
        for index in (0,-1):
            run=self.c.post(self.path+"adopt",json=dict(index=index)).json
            self.assertEqual(run["steps"]["final"]["adopted"],index)
            self.assertEqual(run["steps"]["final"]["output"],"答案")
        import io,zipfile,xml.etree.ElementTree as ET
        doc=self.c.get("/api/word/"+self.rid+"/final/1").data
        with zipfile.ZipFile(io.BytesIO(doc)) as f:
            xml=ET.fromstring(f.read("word/document.xml"))
            self.assertIn("新案","".join(xml.itertext()))
        self.assertEqual(len(self.calls),2)

    def test_learning_respects_scope_and_caps(self):
        body=dict(roles=TEAM,size="quick",goal="测试")
        for _ in range(5):
            self.assertFalse(self.c.post("/api/preview",json=body).json["routing"]["history"])
            self.start()
            self.c.post(self.path+"rate",json={"stars":1})
            self.c.post("/api/feedback/"+self.rid,json={"value":"rework"})
        plan=self.c.post("/api/preview",json=body).json["routing"]
        self.assertEqual(plan["history"]["final"]["codex"]["firstPass"],0)
        self.assertLess(plan["history"]["final"]["codex"]["score"],0)
        space=self.c.post("/api/projects",json={"name":"新项目"}).json
        self.assertFalse(self.c.post("/api/preview",json=dict(body,project=space["id"])).json["routing"]["history"])
        economy=self.c.post("/api/preview",json=dict(body,economy=True)).json
        self.assertNotIn("deepseek",economy["routing"]["allowed"])
        self.assertEqual(economy["routing"]["total"],1)

    def test_steering_only_affects_not_yet_dispatched_steps(self):
        import threading
        gate=threading.Event()
        def answer(msg):
            gate.wait(3)
            return "ok"
        self.reply=answer
        r=self.c.post("/api/runs",json=dict(goal="示例",size="draft",roles=TEAM,accept="标准甲")).json
        self.rid=r["id"]
        try:
            self.assertEqual(self.c.post("/api/runs/"+self.rid+"/steer",json={"note":"要求乙"}).status_code,200)
        finally:
            gate.set()
        self.wait()
        self.assertEqual(len(self.calls),2)
        self.assertIn("标准甲",self.calls[0][1])
        self.assertNotIn("要求乙",self.calls[0][1])
        self.assertIn("要求乙",self.calls[1][1])
