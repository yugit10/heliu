import unittest
import tempfile
from pathlib import Path
import time
import routing
from workflow import ROLES
from engine import Engine


class Discussion(unittest.TestCase):
    def simulate(self,parent="追问",other="通过",max_calls=8):
        def output(role,prompt,stop):
            step=prompt.split("「")[1].split("」")[0]
            if step=="审阅任务 B":
                return "【"+parent+"】设备是否已经存在？"
            if step=="审阅任务 A":
                return "【"+other+"】"
            if step=="汇总交付":
                return "【待核实】"
            if step.startswith("修订成果"):
                return "【异议】仍缺证据"
            return "回复"
        with tempfile.TemporaryDirectory() as folder:
            e=Engine(Path(folder)/"run.db",output)
            pref=routing.prepare("研究方案",ROLES,dict(total=max_calls),{k:dict(ready=True) for k in routing.LIMITS})
            run=e.start("研究方案",ROLES,pref)
            for _ in range(500):
                run=e.get(run["id"])
                if run["status"]!="running":break
                time.sleep(.005)
            self.assertEqual(run["status"],"done")
            self.assertLessEqual(len(run["routing"]["attempts"]),max_calls)
            self.assertEqual(run["acceptance"],"待核实")
            return run

    def test_question(self):
        r=self.simulate()
        self.assertEqual(r['discussion'][0]['added'],["reply_1","revise_1"])
        self.assertIn("revise_1",r["steps"]["final"]["needs"])
        self.assertIn("轮数",r["notice"])

    def test_arbitrate(self):
        r=self.simulate("异议","修订",10)
        self.assertIn("judge_1",r["steps"])

    def test_spend_no_extra_when_not_needed(self):
        self.assertEqual(len(self.simulate("通过")["steps"]),6)
        self.assertEqual(len(self.simulate("异议","异议",6)["steps"]),6)


    def test_no_unbounded_revisions(self):
        r=self.simulate("异议","通过",12)
        self.assertEqual(len(r["discussion"]),1)
        self.assertEqual(len(r["routing"]["attempts"]),8)
        self.assertEqual(r["acceptance"],"待核实")
