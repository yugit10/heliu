import tempfile
import unittest
from pathlib import Path
from app import create_app
from projects import Projects
from workflow import ROLES
from unittest.mock import patch


class Spaces(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'spaces.db'
        self.client=create_app(self.path,lambda *args:'ok').test_client()

    def test_documents_isolated(self):
        a,b=[self.client.post('/api/projects',json=dict(name=n,memory=n)).json for n in ('项目甲','项目乙')]
        url='/api/projects/'+a["id"]+'/files'
        files=self.client.post(url,json=dict(name="例子.md",text="虚拟资料")).json['files']
        f=next(iter(files))
        store=Projects(self.path)
        with self.assertRaises(ValueError):
            store.snapshot(dict(project=b["id"],files=[f]))
        self.assertFalse(store.snapshot(dict(project=a["id"]))['context'])
        snap=store.snapshot(dict(project=a["id"],files=[f],remember=True))
        self.client.post(url,json=dict(remove=f))
        self.assertIn("虚拟资料",snap['context'])
        self.assertIn("项目甲",snap['context'])
        self.assertFalse(store.get(a["id"])["files"])

    def test_persist_project_preferences(self):
        a=self.client.post('/api/projects',json=dict(name="测试")).json
        self.client.post('/api/settings',json=dict(project=a['id'],dayCny=0.9))
        self.assertEqual(Projects(self.path).get(a['id'])['settings']['dayCny'],0.9)
        self.assertEqual(self.client.get('/api/setup').json['settings']['dayCny'],3)
