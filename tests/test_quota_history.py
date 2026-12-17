from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest

from unittest.mock import patch

from quotas import QuotaHistory, Quotas, google_windows


class TestQuotaHistory(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.history=QuotaHistory(Path(folder.name)/"test.db")
        self.now=datetime.now().replace(hour=12,minute=0,second=0)

    def record(self,left,days=0,minutes=0,provider="agy"):
        self.history.record(provider,dict(checked=(self.now+timedelta(days=days,minutes=minutes)).timestamp(),
                                         windows=[dict(label="每周",left=left)]))

    def test_latest_success_for_each_window(self):
        self.record(70)
        self.record(20,minutes=5)
        self.record(65,minutes=3)
        self.record(93,provider="codex")
        self.history.record("agy",dict(error="模拟失败",checked=self.now.timestamp()+600))
        rows=self.history.week()
        self.assertEqual([(r["provider"],r["left"]) for r in rows],[("agy",20),("codex",93)])

    def test_retention_missing_days_and_reset(self):
        self.record(10,days=-7)
        self.record(0,days=-6)
        self.record(100)
        self.record(22,provider="deepseek")
        self.assertEqual([r["left"] for r in self.history.week()],[0,100])

    def test_shared_windows_and_history(self):
        item=google_windows(
            "Gemini Models\tFive Hour Limit Remaining\t91%\t2030-01-01T00:00:00Z\n"
            "Claude and GPT models\tWeekly Limit Remaining\t35.5%\t\n"
            "Claude and GPT models\tFive Hour Limit Remaining\t0%\t")
        self.assertTrue(item["available"])
        self.assertEqual(item["windows"][0]["reset"],1893456000)
        self.assertEqual(item["claude"][1],dict(label="5 小时",left=0,shared=True,reset=None))
        item["checked"]=self.now.timestamp()
        self.history.record("agy",item)
        self.assertEqual({(v["provider"],v["label"]):v["left"] for v in self.history.week()},
                         {("agy","5 小时"):91,("claude","Claude/GPT · 每周"):35.5,("claude","Claude/GPT · 5 小时"):0})
        q=Quotas()
        q.fetchers["agy"]=lambda:item
        with patch("providers.catalog",return_value={"agy":{"ready":True},"claude":{"ready":True}}):
            q.read("agy")
            self.assertFalse(q.options()["claude"]["ready"])
            self.assertTrue(q.options()["agy"]["ready"])

    def test_partial_groups_and_missing_model(self):
        item=google_windows("Claude Models\t5-hour Limit Remaining\t84%\t")
        self.assertIsNone(item["available"])
        self.assertEqual(item["windows"],[])
        self.assertEqual(item["claude"],[dict(label="5 小时",left=84,shared=False,reset=None)])
        q=Quotas()
        q.fetchers["agy"]=lambda:item
        with patch("providers.catalog",return_value={"agy":{"ready":True},"claude":{"ready":False}}):
            q.read("agy")
            self.assertEqual(q.options()["claude"],dict(ready=False,remaining=84))
        self.assertEqual(google_windows("Gemini Models\tWeekly Limit Remaining\t20%")["claude"],[])
        with self.assertRaises(RuntimeError):
            google_windows("Claude and GPT models\tWeekly Limit Remaining\t105%")
