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
    if mode not in ("自动", "自定义", *PREFERENCES) or type(total) is not int or total not in (6,7,8):
        raise ValueError("请选择分工策略和总上限")
    return dict(mode=mode, limits=normalized, total=total)


def prepare(goal, roles, settings, options, important=False):
    p = policy(settings)
    group = p["mode"]
    if group == "自动":
        group = ("开发" if re.search(r"编程|代码|程序|接口|调试|架构|python|sql|javascript|debug", goal, re.I)
                 else "写作" if re.search(r"润色|文案|演讲稿|推文|写作|改写|撰写", goal) else "通用")
    preferred = ([roles[role]["provider"] for _, _, role, *_ in STEPS]
                 if group == "自定义" else list(PREFERENCES[group]))
    allowed = {k: n for k, n in p["limits"].items() if n and options.get(k, {}).get("ready")}
    if important is not True:
        allowed.pop("claude", None)
    if "claude" in allowed:
        preferred[3] = "claude"
    p.update(group=group, allowed=allowed, preferred=dict(zip(KEYS, preferred)), attempts=[], excluded=[])
    return p


def allocate(p, steps):
    keys = [k for k in KEYS if steps[k]["status"] == "pending"]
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
        score = sum((12 if k in ("plan","final") else 8) for k in keys if plan[k] == p["preferred"][k])
        score += 14 * len(set(plan.values()) - {None, "claude"})
        score += 20 * (plan["work_a"] != plan["work_b"])
        score += 50 * (plan["review_a"] != plan["work_b"])
        score += 50 * (plan["review_b"] != plan["work_a"])
        score += 6 * (plan["review_a"] != plan["review_b"])
        score += 15 * (plan["review_a"] == "claude")
        if score > high:
            high, best = score, dict(zip(keys,choice))
    return best
