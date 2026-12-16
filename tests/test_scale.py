import tempfile
from pathlib import Path
import unittest
import routing
from workflow import ROLES,new_steps
from budget import Ledger

class Scale(unittest.TestCase):
    def test_select(self):
        for q,n in [('2+3等于几',1),('润色这句话',2),('对比不同选项',3),('研究提案',6)]:
            self.assertEqual(len(new_steps(routing.complexity(q))),n)

    def test_reserve_and_low(self):
        opts={k:dict(ready=True) for k in routing.LIMITS}
        opts['agy']['remaining']=2
        opts['deepseek']['balance']=0.01
        plan=routing.prepare('比较方案',ROLES,{},opts)
        self.assertEqual(set(plan['allowed']),{'codex'})
        opts['agy']['remaining']=15
        self.assertIn('agy',routing.prepare('普通',ROLES,{},opts)['penalty'])

    def test_persistent_budget(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger=Ledger(Path(folder)/'money.db')
            policy=dict(taskCny=0.1,dayCny=0.1)
            first=ledger.reserve('one',policy,'abc')
            with self.assertRaises(ValueError):
                ledger.reserve('two',policy,'abc')
            ledger.settle(first,dict(prompt_tokens=100,completion_tokens=10))
            self.assertEqual(ledger.today(),280)
            ledger.reserve('two',policy,'abc')
