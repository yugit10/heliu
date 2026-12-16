"""Expenses are stored in millionths of a yuan; reservations survive cancellation."""
import sqlite3
import time
from contextlib import closing

MAX_OUTPUT = 8192


def reserve_amount(prompt):
    return (len(prompt.encode()) + 512) * 2 + MAX_OUTPUT * 8


def estimate(usage):
    if not usage or not all(k in usage for k in ("prompt_tokens","completion_tokens")):
        return None
    cached = usage.get("prompt_cache_hit_tokens", 0)
    return round((usage["prompt_tokens"] - cached)*2 + cached*0.04 + usage["completion_tokens"]*8)


class Ledger:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS costs(
                id INTEGER PRIMARY KEY, run TEXT, stamp REAL, amount INTEGER, settled INTEGER DEFAULT 0)""")

    def today(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT coalesce(sum(amount),0) FROM costs WHERE date(stamp,'unixepoch','localtime')=date('now','localtime')").fetchone()[0]

    def reserve(self, run, route, prompt):
        amount = reserve_amount(prompt)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            task = db.execute("SELECT coalesce(sum(amount),0) FROM costs WHERE run=?", (run,)).fetchone()[0]
            if task + amount > route.get("taskCny",0.5)*1e6 or self.today()+amount > route.get("dayCny",3)*1e6:
                raise ValueError("DeepSeek 剩余预算不足以预留本次请求，已跳过。")
            return db.execute("INSERT INTO costs(run,stamp,amount) VALUES (?,?,?)",(run,time.time(),amount)).lastrowid

    def settle(self, entry, usage):
        amount = estimate(usage)
        if amount is not None:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("UPDATE costs SET amount=?,settled=1 WHERE id=?",(amount,entry))
        return amount
