"""Small deterministic assignment problem. The caps count attempted step calls."""
from itertools import product
from collections import Counter
import re

from workflow import STEPS

KEYS = [s[0] for s in STEPS]
LIMITS = dict(codex=4, deepseek=2, agy=4, claude=0)
PREFERENCES = {
    "通用": ("codex", "deepseek", "agy", "deepseek", "agy", "codex"),
    "开发": ("codex", "deepseek", "codex", "agy", "agy", "codex"),
    "写作": ("codex", "deepseek", "agy", "deepseek", "codex", "agy"),
}


def policy(data):
    if not isinstance(data, dict):
        raise ValueError("分工设置格式错误")
    limits = data.get("limits", LIMITS)
    if not isinstance(limits, dict):
        raise ValueError("请设置每家调用上限")
    normalized = {}
    for provider, default in LIMITS.items():
        cap = limits.get(provider, default)
        if type(cap) is not int or not 0 <= cap <= (1 if provider == "claude" else 8):
            raise ValueError("每家限 0–8 次，Claude 限 0–1 次")
        normalized[provider] = cap
    mode = data.get("mode", "自动")
    total = data.get("total", 8)
    if mode not in ("自动", "自定义", *PREFERENCES) or type(total) is not int or not 6<=total<=12:
        raise ValueError("请选择分工策略和总上限")
    rounds=data.get("rounds",1)
    if type(rounds) is not int or not 0<=rounds<=2:
        raise ValueError("讨论轮数仅支持 0 到 2 轮")
    result = dict(adapt=data.get("adapt",True) is True,mode=mode, limits=normalized, total=total,rounds=rounds)
    for name,default,maximum in (("taskCny",0.5,10000),("dayCny",3,100000),("low",20,100),("reserve",5,100)):
        value=data.get(name,default)
        if type(value) not in (int,float) or not 0 <= value <= maximum:
            raise ValueError("预算或百分比超出范围")
        result[name]=round(value,2)
    if result["reserve"] > result["low"]:
        raise ValueError("保留线不能高于降频线")
    return result


def complexity(goal, requested="auto", important=False):
    if requested not in ("auto","quick","draft","compare","full"):
        raise ValueError("任务规模无效")
    if important:
        return "full"
    if requested!="auto":
        return requested
    if len(goal)>1200 or re.search("科研|研究|论文|实验设计|全面|多阶段|交叉审|互审|大型|联调|工作坊|读书会",goal):
        return "full"
    if re.search("对比|比较|分析|评估|方案|计划|编程|代码|设计|架构|调试",goal):
        return "compare"
    if re.search("润色|文案|撰写|写一|改写|起草|写作|推文|邮件",goal):
        return "draft"
    if len(goal)<120 and re.search(r"[？?]|多少|几[。 ]?$|翻译|解释|是什么|算一下|只回答|^[\d+*/=(). -]+$",goal):
        return "quick"
    return "compare"


def prepare(goal, roles, settings, options, important=False, requested="auto"):
    p = policy(settings)
    p["shape"] = complexity(goal, requested, important)
    group = p["mode"]
    if group == "自动":
        group = ("开发" if re.search(r"编程|代码|程序|接口|调试|架构|python|sql|javascript|debug", goal, re.I)
                 else "写作" if re.search(r"润色|文案|演讲稿|推文|写作|改写|撰写", goal) else "通用")
    preferred = ([roles[role]["provider"] for _, _, role, *_ in STEPS]
                 if group == "自定义" else list(PREFERENCES[group]))
    allowed = {k: n for k, n in p["limits"].items() if n and options.get(k, {}).get("ready")}
    p["warnings"], p["penalty"] = [], {}
    for k in list(allowed):
        percent = options[k].get("remaining",100)
        if percent<=0 or (percent < p["reserve"] and not important):
            allowed.pop(k)
            p["warnings"].append(options[k].get("name",k)+" 触发保留线")
        elif percent < p["low"]:
            p["penalty"][k] = 38
            p["warnings"].append(options[k].get("name",k)+" 优先级已降低")
    if "deepseek" in allowed:
        balance=options["deepseek"].get("balance",float("inf"))
        room=min(balance,p["taskCny"],p["dayCny"]-options["deepseek"].get("spent",0))
        if room < 0.07:
            allowed.pop("deepseek")
            p["warnings"].append("DeepSeek 余额或预算不足")
        elif room < 0.15:
            allowed["deepseek"]=1
    if p["shape"]=="quick":
        preferred[-1]="deepseek"
    if important is not True:
        allowed.pop("claude", None)
    if "claude" in allowed:
        preferred[3] = "claude"
    p.update(group=group, allowed=allowed, preferred=dict(zip(KEYS, preferred)), attempts=[], excluded=[])
    return p


def allocate(p, steps):
    keys = [k for k in steps if steps[k]["status"] == "pending"]
    if not keys:
        return {}
    used = Counter(a["provider"] for a in p["attempts"])
    left = {k: n - used[k] for k,n in p["allowed"].items() if k not in p["excluded"] and n > used[k]}
    if len(p["attempts"]) + len(keys) > p["total"] or sum(left.values()) < len(keys):
        return None
    fixed = {k:s.get("provider") for k,s in steps.items() if k not in keys}
    pool = [[v for v in left if v != "claude" or k == "review_a"] for k in keys]
    best, high = None, -10000
    for choice in product(*pool):
        if any(choice.count(k)>cap for k,cap in left.items()):
            continue
        plan = {**fixed, **dict(zip(keys,choice))}
        score = sum((12 if k in ("plan","final") else 8) for k in keys if plan[k] == p["preferred"].get(k))
        score += sum(p.get("history",{}).get(k.split("_",1)[0],{}).get(v,{}).get("score",0) for k,v in zip(keys,choice))
        if p.get("decision"):
            # Prioritize the chosen lead while still reserving independent reviews.
            score += sum(16 if k in ("plan","final") else 5 for k in keys if plan[k]==p["preferred"].get(k))
            score -= 12 * choice.count("deepseek")
        else:
            score += 14 * len(set(plan.values()) - {None, "claude"})
        for a,b,weight in (("work_a","work_b",20),("review_a","work_b",50),("review_b","work_a",50),("review_a","review_b",6)):
            if a in plan and b in plan and plan[a]!=plan[b]:
                score += weight
        score += 15 * (plan.get("review_a") == "claude")
        score -= sum(p.get("penalty",{}).get(k,0) for k in choice)
        if score > high:
            high, best = score, dict(zip(keys,choice))
    return best
