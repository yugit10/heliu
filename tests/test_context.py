import unittest
from pathlib import Path
import tempfile
import time
from unittest.mock import patch
from app import create_app
from contextpack import excerpt
from providers import read_usage
from workflow import ROLES,packed_prompt,new_steps


class ContextTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        catalog=patch("providers.catalog",return_value={k:dict(ready=True) for k in ("codex","agy","deepseek","claude")})
        catalog.start()
        self.addCleanup(catalog.stop)
        self.calls=[]
        self.roles={k:dict(r,provider="codex") for k,r in ROLES.items()}
        self.app=create_app(Path(folder.name)/"test.db",self.invoke)
        self.c=self.app.test_client()
        self.body=dict(goal="检索荧光光谱",roles=self.roles,size="draft")

    def invoke(self,role,prompt,stop):
        self.calls.append(prompt)
        if len(self.calls)==1 and getattr(self,"simulate_failure",False):
            raise ValueError("maximum context length")
        return "测试成果"

    def wait(self,url):
        for _ in range(250):
            r=self.c.get(url).json
            if r["status"]!="running":return r
            time.sleep(.02)
        self.fail("timeout")

    def start(self,**kw):
        response=self.c.post("/api/runs",json=dict(self.body,**kw))
        self.assertEqual(response.status_code,201,response.json)
        return "/api/runs/"+response.json["id"]

    def test_context_error_stops_fallback_and_preserves_other_work(self):
        self.simulate_failure=True
        url=self.start(size="compare")
        r=self.wait(url)
        self.assertEqual(r["status"],"stopped")
        self.assertTrue(r["blocked"])
        self.assertEqual(len(self.calls),2)
        self.assertEqual(sum(s["status"]=="done" for s in r["steps"].values()),1)
        self.assertEqual(self.c.post(url+"/resume",json={}).status_code,200)
        r=self.wait(url)
        self.assertEqual(r["status"],"done")
        self.assertTrue(r["compactInput"])
        self.assertEqual(len(r["routing"]["attempts"]),4)
        self.assertEqual(len(self.calls),4)
        self.assertIn("测试成果",self.c.get(url+"/handoff").json["text"])

    def test_staged(self):
        url=self.start(staged=True)
        self.assertEqual(self.wait(url)["status"],"stopped")
        self.assertEqual(len(self.calls),1)
        self.c.post(url+"/steer",json=dict(note="按时间排序"))
        self.c.post(url+"/resume",json={})
        self.assertEqual(self.wait(url)["status"],"done")
        self.assertNotIn("按时间排序",self.c.get(url+"/prompt/work_b").json["prompt"])
        self.assertIn("按时间排序",self.calls[1])

    def test_smart_file_and_preview(self):
        p=self.c.post("/api/projects",json=dict(name="演示")).json
        url="/api/projects/"+p["id"]+"/files"
        content="背景"*9500+"荧光光谱"+"后记"*14000
        p=self.c.post(url,json=dict(name="记录.md",text=content)).json
        obj=dict(self.body,project=p["id"],files=list(p["files"]))
        self.assertEqual(self.c.post("/api/preview",json=obj).status_code,400)
        obj.update(extract=True)
        preview=self.c.post("/api/preview",json=obj).json
        self.assertLessEqual(len(preview["context"]),16000)
        self.assertIn("荧光光谱",preview["context"])
        self.assertIn("inputInfo",preview["steps"]["final"])
        url=self.start(**obj,digest=preview["digest"])
        self.assertEqual(self.wait(url)["status"],"done")
        self.assertTrue(all(preview["context"] in prompt for prompt in self.calls))
        self.assertEqual(self.c.get("/api/projects").json[0]["files"],p["files"])

    def test_pack_middle_and_frozen_goal(self):
        body="首段"+"甲"*18000+"荧光光谱"+"乙"*17000+"尾段"
        self.assertIn("荧光光谱",excerpt(body,1200,self.body["goal"]))
        run=dict(self.body,criteria="交付表格",steering=["使用克"],steps=new_steps())
        for s in run["steps"].values():s.update(output=body,steeringCount=1)
        prompt,info=packed_prompt(run,"final")
        self.assertLessEqual(info["estimated"],info["budget"])
        self.assertEqual(len(info["parts"]),5)
        self.assertGreaterEqual(prompt.count("荧光光谱"),6)
        self.assertIn("交付表格",prompt)
        self.assertIn("使用克",prompt)

    def test_cli_usage(self):
        self.assertFalse(read_usage(b'bad data'))
        self.assertEqual(read_usage(b'{"type":"turn.completed","usage":{"input_tokens":92,"cached_input_tokens":81,"output_tokens":12}}'),dict(prompt_tokens=92,cached_tokens=81,completion_tokens=12))
