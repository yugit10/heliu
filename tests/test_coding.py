import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from app import create_app
import source_tree as tree


def reply(old="1",new="2",done=True,name="main.py"):
    return json.dumps(dict(summary="调整取值 "+new,next="核查边界",done=done,
        edits=[dict(path=name,before="v = "+old,after="v = "+new)]))


class Engineering(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp=Path(temp.name)
        self.root=self.tmp/"测试 工程"
        self.root.mkdir()
        self.file=self.root/"main.py"
        self.original=b"\xef\xbb\xbfv = 1\r\n"
        self.file.write_bytes(self.original)
        (self.root/"notes.txt").write_text("readonly")
        self.db=self.tmp/"data.db"
        catalog=patch("providers.catalog",side_effect=lambda:{k:dict(ready=True) for k in ("codex","agy","claude","deepseek")})
        catalog.start()
        self.addCleanup(catalog.stop)
        self.calls=[]
        self.next=lambda _:reply()
        self.app=create_app(self.db,self.invoke)
        self.c=self.app.test_client()
        self.pid=self.post("connect",root=str(self.root))["id"]
        self.obj=dict(project=self.pid,goal="更改变量",paths=["main.py","notes.txt"],write=["main.py"],
                      chain=["codex","agy"],total=4,background="样例项目")

    def invoke(self,role,prompt,stop):
        self.calls.append((role["provider"],prompt))
        if report:=role.get("_report"):
            report("已接收输入")
            report("已接收输入")
        return self.next(role["provider"])

    def test_dispatch_strategy_and_stale_preview(self):
        options=dict(self.obj,chain=["agy"],followStrategy=True)
        prev=self.post("preview",**options)
        self.assertEqual(prev["policy"]["decision"]["primary"],"codex")
        self.c.post("/api/dispatch",json={"strategy":"split"})
        self.post("start",bad=True,digest=prev["digest"],**options)
        self.assertFalse(self.calls)
        self.start(**options)
        self.assertEqual(self.wait()["dev"]["active"],"agy")
        self.assertEqual([k for k,_ in self.calls],["agy"])

    def post(self,action,bad=False,**obj):
        r=self.c.post("/api/code/"+action,json=obj)
        self.assertEqual(r.status_code,400 if bad else 200,(action,r.json))
        return r.json

    def start(self,**options):
        obj={**self.obj,**options}
        prev=self.post("preview",**obj)
        r=self.post("start",digest=prev["digest"],**obj)
        self.rid=r["id"]
        return r

    def wait(self):
        for _ in range(500):
            r=self.c.get("/api/runs/"+self.rid).json
            if r["status"]!="running":return r
            time.sleep(.02)
        self.fail("timeout")

    def act(self,r,action,bad=False,**data):
        return self.post(r["id"]+"/"+action,bad,head=r["dev"]["head"],confirm=True,**data)

    def split_task(self):
        (self.root/"helper.py").write_text("v = 1")
        return dict(self.obj,paths=["main.py","helper.py","notes.txt"],write=["main.py","helper.py"],
            total=2,verify="unit",parallel=[dict(provider="codex",paths=["main.py"],note="调整入口"),
                                          dict(provider="agy",paths=["helper.py"])])

    def test_parallel_is_concurrent_and_merges_once(self):
        obj=self.split_task()
        preview=self.post("preview",**obj)
        barrier=threading.Barrier(2,timeout=4)
        def work(k):
            barrier.wait()
            return reply() if k=="codex" else reply(new="3",name="helper.py")
        self.next=work
        with patch("isolated.run",side_effect=lambda files,cmd:dict(command=cmd,status="命令成功")) as run:
            self.start(**obj)
            r=self.wait()
        self.assertEqual(r["status"],"done",r.get("checkpoint"))
        self.assertEqual(dict(self.calls),{job["provider"]:job["prompt"] for job in preview["parallel"]})
        self.assertIn("调整入口",dict(self.calls)["codex"])
        self.assertNotIn("调整入口",dict(self.calls)["agy"])
        self.assertTrue(all("readonly" in msg and "v = 2" not in msg for _,msg in self.calls))
        self.assertEqual(len(self.calls),2)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0],{"main.py":self.original.replace(b"1",b"2"),"helper.py":b"v = 3","notes.txt":b"readonly"})
        self.assertNotIn("helper.py",self.act(r,"diff",key="turn1")["diff"])
        self.assertEqual(self.file.read_bytes(),self.original)
        self.act(r,"apply")
        self.assertEqual((self.root/"helper.py").read_text(),"v = 3")
        self.act(r,"undo")
        self.assertEqual(self.file.read_bytes(),self.original)
        self.assertEqual((self.root/"helper.py").read_text(),"v = 1")

    def test_parallel_bounds_and_partial_result(self):
        obj=self.split_task()
        for change in (dict(total=3),dict(verify=""),dict(repair=True),dict(explore=True),dict(write=obj["paths"]),
                       dict(parallel=[obj["parallel"][0],dict(provider="agy",paths=["main.py"])])):
            self.post("preview",True,**{**obj,**change})
        with patch("isolated.run") as run:
            self.start(**obj)  # Both try to write main.py.
            r=self.wait()
        self.assertIn("超出可写",r["steps"]["turn2"]["error"])
        self.assertIn("v = 2",self.act(r,"diff",key="turn1")["diff"])
        self.assertEqual(r["dev"]["head"],r["dev"]["base"])
        self.assertEqual(len(self.calls),2)
        run.assert_not_called()
        self.act(r,"apply",True)
        self.act(r,"continue",True,provider="codex")
        self.assertEqual(self.file.read_bytes(),self.original)

    def test_parallel_three_sides_failed_validation(self):
        obj=self.split_task()
        obj.update(total=3,new=["other.py"])
        obj["chain"].append("deepseek")
        obj["parallel"].append(dict(provider="deepseek",paths=["other.py"]))
        obj["paths"].append("other.py")
        obj["write"].append("other.py")
        def work(k):
            if k=="deepseek":
                return json.dumps(dict(done=True,summary="新增",edits=[dict(path="other.py",before="",after="x=42")]))
            return reply(name="helper.py" if k=="agy" else "main.py")
        self.next=work
        with patch("isolated.run",side_effect=lambda files,cmd:dict(command=cmd,status="未发现测试")) as run:
            self.start(**obj)
            r=self.wait()
        self.assertEqual(len(self.calls),3,r.get("checkpoint"))
        run.assert_called_once()
        self.assertEqual(r["status"],"stopped")
        self.assertIn("x=42",self.act(r,"diff")["diff"])
        self.act(r,"apply",True)
        self.assertFalse((self.root/"other.py").exists())
        with patch("isolated.run",side_effect=lambda files,cmd:dict(command=cmd,status="命令成功")):
            self.act(r,"verify",command="python main.py")
            self.act(r,"apply",True)
            checked=self.act(r,"verify",command=run.call_args.args[1])
        self.assertEqual(checked["status"],"done")
        self.act(checked,"apply")
        self.assertEqual((self.root/"other.py").read_text(),"x=42")
        self.assertEqual(len(self.calls),3)

    def test_parallel_preflight_skips_group(self):
        options=dict(codex=dict(ready=True,remaining=85),agy=dict(ready=True,remaining=1))
        with patch("quotas.Quotas.options",return_value=options):
            self.start(**self.split_task())
            r=self.wait()
        self.assertEqual(r["status"],"stopped")
        self.assertEqual(r["routing"]["attempts"],[])
        self.assertEqual(self.calls,[])
        self.act(r,"continue",True,provider="codex")

    def auto(self):
        obj=self.split_task()
        jobs=obj.pop("parallel")
        jobs[1]["note"]="提取公共函数"
        obj.update(total=3,planner="codex",strengths=dict(agy="擅长依赖分析"))
        return obj,dict(summary="解耦入口与公共函数",contract="采用整数 2",jobs=jobs)

    def test_auto_assignment(self):
        obj,plan=self.auto()
        preview=self.post("preview",**obj)
        self.assertEqual(self.calls,[])
        self.assertIn("擅长依赖分析",preview["prompt"])
        self.next=lambda k:json.dumps(plan) if len(self.calls)==1 else reply(name="main.py" if k=="codex" else "helper.py")
        with patch("isolated.run",side_effect=lambda files,cmd:dict(command=cmd,status="命令成功")) as run:
            self.start(**obj)
            r=self.wait()
        self.assertEqual(r["status"],"done",r.get("checkpoint"))
        self.assertEqual(len(self.calls),3)
        self.assertEqual(self.calls[0],("codex",preview["prompt"]))
        self.assertTrue(all("采用整数 2" in msg for _,msg in self.calls[1:]))
        self.assertEqual([a["key"] for a in r["routing"]["attempts"]],["plan","turn1","turn2"])
        self.assertEqual(r["dev"]["parallel"],plan["jobs"])
        self.assertTrue(all(len(r["steps"][k]["activity"])==1 for k in ("plan","turn1","turn2")))
        run.assert_called_once()

    def test_documents_without_interpreter(self):
        obj,plan=self.auto()
        self.post("preview",True,**dict(obj,verify="docs"))
        names=["方法.md","结论.md"]
        for job,n in zip(plan["jobs"],names):
            job["paths"]=[n]
            (self.root/n).write_text("v = 1")
        obj.update(verify="docs",paths=names,write=names)
        for issue in (True,False):
            self.calls.clear()
            self.next=lambda k:json.dumps(plan) if len(self.calls)==1 else reply(
                name=names[int(k=="agy")],new="2\n<<<<<<< ours" if issue else "2")
            self.start(**obj)
            r=self.wait()
            self.assertEqual(r["status"],"stopped" if issue else "done",r.get("checkpoint"))
            if issue:
                self.act(r,"apply",True)
                self.act(r,"discard")
            else:self.act(r,"apply")
        self.assertEqual((self.root/names[0]).read_text(),"v = 2")

    def test_review_only_never_writes(self):
        obj,plan=self.auto()
        obj.update(reviewOnly=True,verify="",write=[])
        plan["unused"]=["notes.txt"]
        self.post("preview",True,**dict(obj,write=["main.py"]))
        for attack in (False,True):
            self.calls.clear()
            def work(k):
                if len(self.calls)==1:return json.dumps(plan)
                if attack and k=="codex":return reply()
                return json.dumps(dict(done=True,summary="建议核对 "+k,edits=[]))
            self.next=work
            with patch("isolated.run") as run:
                self.start(**obj)
                r=self.wait()
                run.assert_not_called()
            self.assertEqual(r["status"],"stopped" if attack else "done",r.get("checkpoint"))
            self.assertEqual(r["dev"]["state"],"reviewed")
            self.assertIn("建议核对 agy",r["dev"]["summary"])
            self.assertEqual(r["dev"]["changed"],[])
            self.act(r,"apply",True)
            self.assertEqual(self.file.read_bytes(),self.original)

    def test_planner_review_skips_unneeded_model(self):
        obj,plan=self.auto()
        plan["jobs"].pop()
        plan["unused"]=["helper.py"]
        self.next=lambda k:json.dumps(plan) if len(self.calls)==1 else reply()
        self.start(reviewPlan=True,**obj)
        r=self.wait()
        self.assertEqual(r["dev"]["plan"]["state"],"review")
        self.assertEqual(len(self.calls),1)
        with patch("isolated.run",side_effect=lambda files,cmd:dict(command=cmd,status="命令成功")):
            self.act(r,"approvePlan")
            r=self.wait()
        self.assertEqual(len(self.calls),2)
        self.assertEqual(r["dev"]["changed"],["main.py"])
        self.act(r,"approvePlan",True)

    def test_planner_rejects_out_of_scope_and_does_not_retry(self):
        obj,plan=self.auto()
        plan["jobs"][1]["paths"]=["notes.txt"]
        self.next=lambda k:json.dumps(plan)
        self.post("preview",True,**dict(obj,total=2))
        self.start(**obj)
        r=self.wait()
        self.assertEqual(r["status"],"stopped")
        self.assertEqual(len(self.calls),1)
        self.assertIn("超出",r["checkpoint"])
        self.assertEqual(r["dev"]["changed"],[])

    def test_quota_handoff_and_git(self):
        tree.git(self.root,["init","-q"])
        tree.git(self.root,["add","main.py"])
        index=(self.root/".git"/"index").read_bytes()
        self.file.write_bytes(self.original+b"# uncommitted\r\n")
        original=self.file.read_bytes()
        def steps(k):
            if len(self.calls)==1:return reply(done=False)
            if k=="codex":raise ValueError("rate limit")
            return reply("2","3")
        self.next=steps
        self.start()
        r=self.wait()
        self.assertEqual(r["status"],"done",r.get("checkpoint"))
        self.assertEqual([k for k,_ in self.calls],["codex","codex","agy"])
        for word in ("v = 2","核查边界","样例项目","readonly","调整取值 2"):
            self.assertIn(word,self.calls[-1][1])
        self.assertEqual(self.file.read_bytes(),original)
        self.assertIn("v = 3",self.act(r,"diff")["diff"])
        self.assertIn("v = 2",self.act(r,"diff",key="turn1")["diff"])
        self.act(r,"apply")
        self.assertEqual(self.file.read_bytes(),original.replace(b"1",b"3"))
        self.act(r,"undo")
        self.assertEqual(self.file.read_bytes(),original)
        self.assertEqual((self.root/".git"/"index").read_bytes(),index)

    def test_book_explore_and_model_switch(self):
        self.post("book",project=self.pid,book={"决策":"保留时间戳"})
        (self.root/"helper.py").write_text("helper = True")
        (self.root/"secret.py").write_text("private = True")
        self.next=lambda k:json.dumps(dict(summary="读取依赖",next="更新变量",done=False,
            read=dict(path="helper.py",line=1),edits=[])) if k=="codex" else reply()
        models=dict(codex={"mock-code":["high"]},agy={"gemini-test-low":[]})
        with patch("providers.model_options",return_value=models):
            self.start(staged=True,explore=True,recall=True,profiles=dict(codex=dict(model="mock-code",effort="high")))
            r=self.wait()
            self.assertIn("保留时间戳",self.calls[0][1])
            self.assertNotIn("helper = True",self.calls[0][1])
            self.assertNotIn("secret.py",r["dev"]["paths"])
            self.act(r,"continue",provider="agy",profiles=dict(agy=dict(model="gemini-test-low")))
            r=self.wait()
        self.assertIn("helper = True",self.calls[1][1])
        self.assertEqual(r["steps"]["turn1"]["profile"]["effort"],"high")
        self.assertEqual(r["steps"]["turn2"]["profile"]["model"],"gemini-test-low")
        self.act(r,"apply")
        preview=self.post("preview",recall=True,**self.obj)
        self.assertIn("调整取值 2",preview["recall"])
        self.assertNotIn("保留时间戳",self.post("preview",**self.obj)["prompt"])
        self.act(r,"undo")
        self.assertNotIn("调整取值 2",self.post("preview",recall=True,**self.obj)["recall"])

    def test_only_one_repair_in_budget(self):
        self.next=lambda k:reply(str(len(self.calls)),str(len(self.calls)+1),done=True)
        fake=dict(code=1,command="python -m unittest discover -v",status="退出码 1",output="unexpected value",seconds=1)
        with patch("isolated.run",side_effect=lambda files,cmd:dict(fake)) as runner:
            self.start(verify="unit",repair=True)
            r=self.wait()
            self.assertEqual(r["status"],"stopped")
            self.assertEqual(runner.call_count,2)
            self.assertEqual(len(self.calls),2)
            self.assertIn("unexpected value",self.calls[-1][1])
            self.assertNotIn("repairLog",r["dev"])

    def test_verify_permission_and_failure(self):
        self.post("preview",True,verify="python script.py",**self.obj)
        fake=dict(code=1,command="python -m unittest discover -v",status="退出码 1",output="private output",seconds=1)
        with patch("isolated.run",side_effect=lambda files,cmd:dict(fake)) as runner:
            self.start(verify="unit")
            r=self.wait()
            self.assertEqual(r["status"],"stopped")
            self.assertIn(b"v = 2",runner.call_args.args[0]["main.py"])
            handoff=self.act(r,"handoff")["prompt"]
            self.assertIn("退出码 1",handoff)
            self.assertNotIn("private output",handoff)
            self.assertEqual(self.file.read_bytes(),self.original)
            self.act(r,"verify",command="python main.py")
            self.assertEqual(len(self.wait()["dev"]["runs"]),2)
            self.assertEqual(len(self.calls),1)

    def test_manual_switch_pause_and_restart(self):
        self.next=lambda k:reply(done=False) if k=="codex" else reply("2","4")
        self.start(staged=True)
        r=self.wait()
        self.assertEqual(r["status"],"stopped")
        self.c=create_app(self.db,self.invoke).test_client()
        preview=self.act(r,"handoff",note="保留注释")["prompt"]
        self.assertIn("v = 2",preview)
        self.assertEqual(len(self.calls),1)
        self.act(r,"continue",provider="agy",note="保留注释")
        r=self.wait()
        self.assertEqual(r["status"],"done")
        self.assertIn("保留注释",self.calls[1][1])
        self.assertEqual(preview,self.calls[1][1])
        self.assertEqual(len(r["routing"]["attempts"]),2)
        self.assertEqual(self.c.post("/api/runs/"+self.rid+"/resume",json={}).status_code,400)

    def test_stale_external_changes(self):
        prev=self.post("preview",**self.obj)
        self.file.write_text("v = 1 # fresh")
        self.post("start",True,**self.obj,digest=prev["digest"])
        self.start()
        r=self.wait()
        self.file.write_text("user change")
        self.act(r,"apply",True)
        self.assertEqual(self.file.read_text(),"user change")
        self.file.write_text("v = 1 # fresh")
        self.act(r,"apply")
        self.file.write_text("later change")
        self.act(r,"undo",True)
        self.assertEqual(self.file.read_text(),"later change")

    def test_single_writer_stop_and_budget(self):
        gate=threading.Event()
        self.next=lambda k:(gate.wait(5),reply())[1]
        r=self.start(chain=["codex"],total=1)
        try:
            for _ in range(100):
                if self.calls:break
                time.sleep(.02)
            self.post("start",True,**self.obj,digest=self.post("preview",**self.obj)["digest"])
            r=self.act(r,"stop")
        finally:gate.set()
        self.assertEqual(r["status"],"stopped")
        self.act(r,"continue",True,provider="codex")
        self.assertEqual(self.file.read_bytes(),self.original)
        self.act(r,"discard")

    def test_invalid_edits_and_no_retries(self):
        for data in (reply(name="notes.txt"),reply(new="("),reply(name="../bad.py"),"malformed"):
            self.next=lambda k:data
            self.start()
            r=self.wait()
            self.assertEqual(r["status"],"stopped")
            self.assertEqual(len(r["routing"]["attempts"]),1)
            self.assertEqual(r["dev"]["head"],r["dev"]["base"])
            self.act(r,"discard")

    def test_continuous_and_new_file(self):
        def steps(k):
            if len(self.calls)==1:return reply(done=False)
            return json.dumps(dict(done=True,summary="增加文件",edits=[dict(path="new.json",before="",after="{}")]))
        self.next=steps
        self.start(chain=["codex"],paths=["main.py","new.json"],new=["new.json"],write=["main.py","new.json"])
        r=self.wait()
        self.assertEqual(r["status"],"done",r.get("checkpoint"))
        self.assertEqual([c[0] for c in self.calls],["codex","codex"])
        self.act(r,"apply")
        self.assertEqual((self.root/"new.json").read_text(),"{}")
        self.act(r,"undo")
        self.assertFalse((self.root/"new.json").exists())

    def test_filtered_files(self):
        tree.git(self.root,["init","-q"])
        (self.root/".gitignore").write_text("private.py\n")
        for n in ("private.py",".env","secret.json","test.exe"):
            (self.root/n).write_text("test")
        found=self.post("inspect",project=self.pid)
        self.assertEqual({x["name"] for x in found["files"]},{"main.py","notes.txt"})
        for n in ("private.py",".env","secret.json","../outside.py","a:b.py","CON.txt"):
            self.post("file",True,project=self.pid,name=n)
        (self.root/"keys.py").write_text('password = "fake-placeholder-text"')
        self.post("file",True,project=self.pid,name="keys.py")
        os.link(self.file,self.root/"linked.py")
        self.post("file",True,project=self.pid,name="linked.py")

    def test_counts_and_switch_from_single_mode(self):
        self.next=lambda k:reply(done=False) if k=="codex" else reply("2","3")
        self.start(staged=True,chain=["codex"])
        r=self.wait()
        self.act(r,"continue",True,provider="agy")
        self.act(r,"continue",provider="agy",add=True)
        r=self.wait()
        self.assertEqual(self.c.get("/api/runs").json[0]["attention"],"review")
        self.act(r,"rework",value=True)
        report=self.post("report",project=self.pid)
        self.assertEqual((report["manual"],report["rework"],report["calls"]),(1,1,{"codex":1,"agy":1}))
        self.act(r,"discard")
        self.act(r,"forget")
        self.assertFalse(tree.Archive(self.db,self.rid).path.exists())
        self.assertEqual(self.c.get("/api/runs/"+self.rid).status_code,404)

    def test_rollback_on_second_file_io_failure(self):
        before={"main.py":self.original,"notes.txt":b"readonly"}
        after={"main.py":b"v = 3","notes.txt":b"new"}
        put=tree.put
        def fail_second(root,name,old,new):
            if name=="notes.txt":raise PermissionError
            put(root,name,old,new)
        with patch("source_tree.put",side_effect=fail_second):
            with self.assertRaises(PermissionError):
                tree.exchange(self.root,before,after)
        self.assertEqual(self.file.read_bytes(),self.original)
        self.file.write_bytes(after["main.py"])
        tree.exchange(self.root,before,after,recover=True)
        self.assertEqual((self.root/"notes.txt").read_bytes(),after["notes.txt"])

    def test_preflight_reserve_and_prevent_loop(self):
        options=dict(codex=dict(ready=True,remaining=1),agy=dict(ready=True,remaining=60))
        with patch("quotas.Quotas.options",return_value=options):
            self.next=lambda k:reply(done=False) if len(self.calls)==1 else reply("2","1",False)
            self.start()
            r=self.wait()
            self.assertEqual([k for k,_ in self.calls],["agy","agy"])
            self.assertIn("重复版本",r["checkpoint"])
            self.assertIn("v = 2",self.act(r,"diff")["diff"])

    def test_non_repo_ignore_and_subfolder(self):
        sub=self.root/"nested"
        sub.mkdir()
        (sub/".gitignore").write_text("secretfile.txt\n")
        (sub/"secretfile.txt").write_text("private")
        self.post("file",True,project=self.pid,name="nested/secretfile.txt")
        self.assertFalse((self.root/".git").exists())
