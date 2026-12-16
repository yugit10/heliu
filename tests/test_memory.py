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
