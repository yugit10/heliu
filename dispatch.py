"""Device-wide priorities. Changes only affect new previews."""
import re
import sqlite3
from contextlib import closing

MODES={"gpt":"GPT 主力","split":"核心 GPT · 日常 Gemini"}
NAMES={"codex":"GPT / Codex","agy":"Gemini","deepseek":"DeepSeek"}


def strategy(path,value=None):
    with closing(sqlite3.connect(path)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS dispatch (id INTEGER PRIMARY KEY, mode TEXT NOT NULL)")
        if value is not None:
            if not isinstance(value,str) or value not in MODES:raise ValueError("请选择调度策略")
            db.execute("INSERT OR REPLACE INTO dispatch VALUES(1,?)",(value,))
        row=db.execute("SELECT mode FROM dispatch WHERE id=1").fetchone()
        return row[0] if row and row[0] in MODES else "gpt"


def category(goal):
    for name,pattern in (
        ("建模与算法",r"建模|算法|模型训练|训练模型|深度学习|机器学习|损失函数|神经网络|数学推导|模型设计|实验设计|设计实验|研究方案|模型架构|machine learning"),
        ("核心开发",r"架构|核心代码|关键代码|底层|关键逻辑|核心逻辑|重构|性能优化|并发|死锁|复杂.{0,8}(问题|调试|bug)|architecture|\brefactor\b"),
        ("资料与写作",r"文献|整理|论文|审阅|报告|资料|文档|润色|翻译|初稿|撰写|总结|摘要|写作"),
        ("日常开发",r"开发|应用|项目|网页|前端|界面|代码|程序|测试|样式|按钮|修复|调试|python|javascript|css|\bui\b|\bbug\b"),
    ):
        if re.search(pattern,goal,re.I):return name
    return "通用任务"


def decide(mode,goal,policy,options,pool=("codex","agy"),minimum=1,important=False):
    kind=category(goal)
    core=important or kind in ("建模与算法","核心开发")
    first="codex" if mode=="gpt" or core else "agy"
    order=(first,"agy" if first=="codex" else "codex")
    available=[]
    for k in order:
        opt=options.get(k,{})
        left=opt.get("remaining",100)
        if (k in pool and policy["limits"][k]>=minimum and opt.get("ready")
                and left>0 and (important or left>=policy["reserve"])):
            available.append((left<policy["low"],k))
    best=min(available,key=lambda row:row[0])[1] if available else None
    reason="重要审阅" if important else kind
    if best and best!=first:
        reason+="，"+NAMES[first]+(" 触发降频线" if any(k==first for _,k in available) else " 未入选或可用额度不足")
    return dict(strategy=mode,label=MODES[mode],category=kind,primary=best,reason=reason)


def plan(p,mode,goal,options,requested,important):
    if p["mode"]!="自动":return
    decision=decide(mode,goal,p,options,p["allowed"],important=important)
    lead=decision["primary"]
    if not lead:
        if "deepseek" not in p["allowed"]:raise ValueError("没有可用的主力模型，请检查登录、额度和上限")
        lead=decision["primary"]="deepseek"
        decision["reason"]+="，订阅渠道不可用，按预算使用 DeepSeek"
    peer="agy" if lead=="codex" else "codex"
    p["decision"]=decision
    p["preferred"].update(plan=lead,work_a=lead,work_b=peer,review_a=lead,review_b=peer,final=lead)
    if "claude" in p["allowed"]:p["preferred"]["review_a"]="claude"
    if (requested=="auto" and mode=="split" and not important
            and decision["category"] not in ("建模与算法","核心开发")
            and p["shape"]!="full" and not re.search("比较|对比|独立方案|双模型|交叉|互审",goal)):
        p["shape"]="quick"
