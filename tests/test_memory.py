from pathlib import Path
import tempfile
import unittest
from app import create_app
from memory import Memory
from projects import Projects


class MemoryTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path=Path(folder.name)/"memory.db"
        self.c=create_app(path,lambda *_:"ok").test_client()
        self.mem=Memory(path,Projects(path))
        self.a,self.b=[self.c.post("/api/projects",json=dict(name=x)).json["id"] for x in ("甲","乙")]

    def test_candidates(self):
        run=dict(id="task",project=self.a,goal="以后请写明验证条件",routing=dict(total=6),
                 steps=dict(final=dict(output="决定采用初步推断")))
        self.mem.suggest(run)
        self.mem.suggest(run)
        rows=self.mem.rows(self.a)
        self.assertEqual(len(rows),2)
        self.assertEqual(self.mem.select(self.a,"验证条件"),[])
        self.assertFalse(self.mem.rows(self.b))
        m=self.mem.save(self.a,dict(rows[1],status="用户确认"))
        self.assertEqual(m["run"],"task")
        self.assertEqual(len(self.mem.select(self.a,"验证条件")),1)
        with self.assertRaises(ValueError):
            self.mem.save(self.b,m)

    def test_sharing_and_expiry(self):
        self.mem.save(self.a,dict(text="已经过期",status="用户确认",expires=1))
        self.assertFalse(self.mem.select(self.a,"已经过期"))
        p=self.mem.save(self.a,dict(kind="偏好",shared=True,text="中文优先",status="用户确认"))
        self.assertEqual(self.mem.select(self.b,"中文优先")[0]["id"],p["id"])
        with self.assertRaises(ValueError):
            self.mem.save(self.b,p)
        obj=dict(project=self.b,remember=True)
        snap={}
        self.mem.attach(obj,snap,"中文优先")
        self.assertIn("中文优先",snap["context"])
        with self.assertRaises(ValueError):
            self.mem.attach(dict(obj,digest=snap["digest"],omit=[p["id"]]),{},"中文优先")

    def test_import_is_untrusted(self):
        rows=[dict(text="测试导入",kind="决策",status="实际验证",shared=True)]
        self.assertEqual(self.c.post("/api/memory/import",json=dict(items=rows)).json["count"],1)
        self.assertFalse(self.mem.select("","测试"))
        self.assertFalse(self.mem.rows(self.b))

    def test_conflict_and_ranking(self):
        first=self.mem.save(self.a,dict(text="采用甲系统",topic="选型",status="实际验证"))
        second=self.mem.save(self.a,dict(text="采用乙系统",topic="选型",status="用户确认"))
        self.assertEqual(second["status"],"存在争议")
        self.assertEqual(self.mem.select(self.a,"介绍选型")[0]["id"],first["id"])
        self.mem.save(self.a,dict(second,status="用户确认",replace=[first["id"]]))
        self.assertEqual(self.mem.select(self.a,"介绍选型")[0]["id"],second["id"])
        self.assertFalse(self.mem.select(self.a,"不相关问题"))

    def test_vault(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve()
            (root/".obsidian").mkdir()
            (root/"sample.md").write_text("虚拟海洋观测",encoding="utf8")
            (root/".obsidian"/"skip.md").write_text("虚拟海洋观测",encoding="utf8")
            def post(**data):
                return self.c.post("/api/vault",json=dict(project=self.a,**data))
            self.assertEqual(post(action="connect",path=str(root)).status_code,200)
            result=post(action="search",query="海洋").json
            self.assertEqual(len(result["results"]),1)
            clip=result["results"][0]
            from workflow import ROLES
            roles={k:dict(r,provider="codex") for k,r in ROLES.items()}
            wrong=self.c.post("/api/preview",json=dict(goal="示例",project=self.b,notes=[clip["id"]],roles=roles))
            self.assertEqual(wrong.status_code,400)
            self.assertEqual(post(action="write",title="示例",text="写入").status_code,400)
            r=post(action="write",title="示例",text="合流草稿",confirm=str(root))
            self.assertIn("合流草稿",(root/r.json["file"]).read_text(encoding="utf8"))
            self.assertEqual((root/"sample.md").read_text(encoding="utf8"),"虚拟海洋观测")

class VaultDiscovery(unittest.TestCase):
    def test_sync(self):
        import json,os
        from unittest.mock import patch
        from vault import Vault
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,APPDATA=folder):
            root=Path(folder)
            config=root/"obsidian"/"obsidian.json"
            config.parent.mkdir()
            v=Vault(root/"local.db",None)
            for name in ("old","new"):
                (root/name/".obsidian").mkdir(parents=True)
            def configure(**pairs):
                config.write_text(json.dumps({"vaults":{k:{"path":str(root/n)} for k,n in pairs.items()}}))
            configure(a="old",b="new")
            self.assertFalse(v.root(""))
            configure(a="old")
            self.assertEqual(v.root(""),str(root/"old"))
            v.index[""]=({},False)
            configure(a="new",b="old")
            self.assertEqual(v.root(""),str(root/"new"))
            self.assertNotIn("",v.index)
            v.connect("","")
            self.assertFalse(v.root(""))
            configure(a="new")
            self.assertFalse(v.root(""))
            config.write_text("invalid")
            self.assertFalse(v.root("other"))
