import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock,patch

import dispatch
import heliu
import performance
import routing
from app import create_app
from workflow import ROLES


class DispatchTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.path=self.folder/"runs.sqlite"
        self.calls=[]
        self.opt={k:dict(ready=True,name=k) for k in routing.LIMITS}
        self.opt["agy"]["model"]="gemini-demo-high"
        for name,value in (("catalog",self.opt),("model_options",dict(agy={"gemini-demo-high":[]},
                              deepseek={"deepseek-flash":["high"]},claude={},codex={}))):
            m=patch("providers."+name,return_value=value)
            m.start()
            self.addCleanup(m.stop)
        self.app=create_app(self.path,self.invoke)
        self.c=self.app.test_client()
        self.q=Mock()
        self.q.read.return_value=dict(windows=[dict(left=80)])
        self.body=dict(goal="整理文档",roles={k:dict(v,provider="codex") for k,v in ROLES.items()})

    def invoke(self,role,prompt,stop):
        self.calls.append(role["provider"])
        role["_usage"].update(prompt_tokens=120,completion_tokens=24,cached_tokens=10)
        role["_report"]("已接收输入")
        return "公开答复"

    def worker(self,command="run",**kw):
        data=dict(goal="整理说明",id="test-001",context="不应存储的原始材料",provider="gemini")
        data.update(kw)
        return heliu.delegate(self.folder,command,data,self.invoke,self.q)

    def preview(self,**kw):
        res=self.c.post("/api/preview",json=dict(self.body,**kw))
        self.assertEqual(res.status_code,200,res.json)
        return res.json

    def test_switch_manual_limits_and_stale_confirmation(self):
        prev=self.preview(size="full")
        self.assertEqual(prev["plan"]["final"],"codex")
        self.assertEqual(list(prev["plan"].values()).count("codex"),4)
        self.assertEqual(self.c.post("/api/dispatch",json=dict(strategy="split")).status_code,200)
        self.assertEqual(dispatch.strategy(self.path),"split")
        self.assertEqual(self.c.post("/api/dispatch",json=dict(strategy="invalid")).status_code,400)
        self.assertEqual(self.c.post("/api/runs",json=dict(self.body,dispatch="gpt")).status_code,400)
        self.assertEqual(self.preview()["plan"],{"final":"agy"})
        self.assertEqual(self.preview(goal="建模设计")["plan"]["final"],"codex")
        self.assertEqual(self.preview(settings=dict(limits={"agy":0}))["plan"]["final"],"codex")
        self.assertNotIn("decision",self.preview(settings=dict(mode="自定义"))["routing"])
        self.assertEqual(self.calls,[])

    def test_quota_priority_and_zero(self):
        for left in (15,2,0):
            self.opt["codex"]["remaining"]=left
            self.assertEqual(self.preview(size="quick")["plan"]["final"],"agy")
        self.assertNotIn("codex",self.preview(important=True,settings=dict(limits={"agy":6}))["routing"]["allowed"])

    def test_bridge_auto_and_trace(self):
        self.assertEqual(self.worker(provider="auto")["action"],"local")
        self.assertEqual(self.worker("plan")["calls"],0)
        dispatch.strategy(self.path,"split")
        self.assertEqual(self.worker(provider="auto",goal="关键架构")["action"],"local")
        self.assertFalse(self.calls)
        r=self.worker(provider="auto")
        self.assertEqual(r["activity"][0]["note"],"已接收输入")
        self.assertNotIn("不应存储",str(r))
        self.assertNotIn("output",self.c.get("/api/delegations").json["items"][0])
        with self.assertRaises(ValueError):self.worker()
        self.assertEqual(self.calls,["agy"])
        heliu.review(self.path,r["id"],dict(decision="已采纳",files="无",checks="已比对"))
        action="/api/delegations/"+r["id"]
        self.assertEqual(self.c.get(action).json["coordinator"]["decision"],"已采纳")
        self.assertEqual(performance.report(self.path)["total"]["reviewed"],0)
        self.c.post("/api/feedback/"+r["id"],json=dict(value="pass",source="codex"))
        self.assertEqual(performance.report(self.path,source="codex")["total"]["firstPass"],1)
        self.assertEqual(performance.report(self.path,source="desktop")["total"]["tasks"],0)
        self.assertEqual(self.c.post(action+"/clear",json={}).status_code,200)
        clean=heliu.receipt(self.path,r["id"])
        self.assertNotIn("output",clean)
        self.assertNotIn("coordinator",clean)
        with self.assertRaises(ValueError):self.worker()

    def test_bridge_limits_and_no_recursion(self):
        self.q.read.return_value=dict(windows=[dict(left=3)])
        for k in ("codex","gemini","deepseek","claude"):
            with self.assertRaises(ValueError):self.worker(provider=k)
        with self.assertRaises(ValueError):self.worker(model="gemini-other")
        self.assertFalse(self.calls)
        self.worker(provider="deepseek",confirm="deepseek",effort="high")
        totals=performance.report(self.path)["total"]
        self.assertEqual(totals["fee"],120*2+24*8)
        self.assertEqual(totals["tokens"],144)
        self.assertEqual(self.calls,["deepseek"])

    def test_bridge_failure_never_retries(self):
        invoke=Mock(side_effect=ValueError("模拟失败"))
        job=dict(id="test-003",goal="草拟说明",provider="gemini")
        r=heliu.delegate(self.folder,"run",job,invoke,self.q)
        self.assertEqual(r["status"],"failed")
        self.assertEqual(invoke.call_count,1)
        self.assertEqual(performance.report(self.path)["total"]["failed"],1)
        self.assertEqual(performance.report(self.path)["total"]["metered"],0)

    def test_history_counts_attempts_not_duplicates(self):
        a=dict(key="final",provider="codex",status="done",time=12,ended=15)
        r=dict(id="abc",goal="设计架构",created=time.time(),status="done",acceptance="已验收",
               routing=dict(attempts=[dict(a,status="failed",time=10,ended=11),a]),
               steps=dict(final=dict(started=12,provider="codex",usage=dict(prompt_tokens=12,completion_tokens=1))))
        self.app.extensions["engine"].save(r)
        data=self.c.get("/api/performance?days=month").json
        row=data["models"][0]
        self.assertEqual([row[k] for k in ("tasks","calls","done","failed","tokens","metered","elapsed","reviewed")],
                         [1,2,1,1,13,1,4,0])
        for value in ("pass","rework",""):
            self.c.post("/api/feedback/abc",json=dict(value=value))
            t=performance.report(self.path)["total"]
            self.assertEqual((t["firstPass"],t["rework"]),(int(value=="pass"),int(value=="rework")))
        self.assertEqual(performance.report(self.path,category="资料与写作")["total"]["tasks"],0)
