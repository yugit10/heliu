"""Expand the graph only after both reviews finish. Never spend the final answer's slot."""
from copy import deepcopy
import re
from routing import allocate


def verdict(text):
    found = re.search(r"(?m)^\s*(?:\*\*)?【(通过|追问|异议|修订|未通过|已验收|待核实)】",text)
    return found[1] if found else "未标注"


def extra(title, role, needs, instruction):
    return dict(title=title,role=role,needs=list(needs),action=instruction,status="pending",
                started=None,ended=None,error="",output="")


def consider(run):
    steps = run["steps"]
    p=run.get("routing",{})
    if not p.get("rounds") or p.get("shape")!="full" or steps["final"]["status"]!="pending":
        return
    if not all(steps[k]["status"]=="done" for k in steps["final"]["needs"]):
        return
    rounds=run.setdefault("discussion",[])
    if rounds and not rounds[-1].get("last"):
        return
    if rounds:
        previous=steps[rounds[-1]["last"]]
        if verdict(previous["output"]) not in ("追问","异议","未通过","修订"):
            return
        objections=[rounds[-1]["source"]]
    else:
        objections=[k for k in ("review_a","review_b") if verdict(steps[k]["output"]) in ("追问","异议","未通过","修订")]
    if not objections:
        return
    if rounds:
        last=steps[rounds[-1]["last"]]["output"].strip()
        if any(last==s["output"].strip() for k,s in steps.items() if k!=rounds[-1]["last"] and k.startswith(("review_","revise"))):
            run["notice"]="争议内容重复，已停止讨论，分歧待核实。"
            return
    if len(rounds)>=p["rounds"]:
        run["notice"]="讨论轮数已用完，定稿需列明未解决的问题。"
        return
    source=objections[0]
    target="work_b" if source=="review_a" else "work_a"
    writer=steps[target]["role"]
    letter=writer.upper()
    i=len(rounds)+1
    prompt=steps[source]["output"]
    question=verdict(prompt)=="追问"
    direct=len(objections)==1 and question
    kinds=["reply","revise"] if direct else ["judge","revise"]
    if question and not direct:
        kinds.insert(0,"reply")
    if len(objections)>1:
        kinds.append("revise_other")
    # Try the complete discussion, a compact arbitration, then revision alone.
    choices=[kinds,["judge","revise"],["revise"]] if len(objections)==1 else [kinds,["judge","revise"],["judge"]]
    for seq in choices:
        trial=deepcopy(steps)
        final=trial.pop("final")
        preferred=p["preferred"].copy()
        added=[]
        for kind in seq:
            name=f"{kind}_{i}"
            if kind=="reply":
                spec=("回应追问 "+letter,writer,"直接回答审阅者的问题，引用现有材料，列明缺失证据。")
                preferred[name]=steps[target]["provider"]
            elif kind=="judge":
                spec=("独立裁决","lead","逐条核验分歧，明确采纳与拒绝的理由、所需修订、仍缺少的证据。禁止凭空补全。")
                preferred[name]=next((k for k in p["allowed"] if k not in (steps["work_a"]["provider"],steps["work_b"]["provider"],"claude")),"codex")
            else:
                role=writer if kind=="revise" else ("a" if writer=="b" else "b")
                spec=("修订成果 "+role.upper(),role,"按质疑逐条修正，提交该部分完整修订稿。末行标注【通过】或确有剩余争议时用【异议】写出具体争议。")
                preferred[name]=steps["work_"+role]["provider"]
            trial[name]=extra(spec[0],spec[1],final["needs"]+added,spec[2])
            added.append(name)
        final["needs"]+=added
        trial["final"]=final
        if allocate(dict(p,preferred=preferred),trial):
            p["preferred"]=preferred
            run["steps"]=trial
            rounds.append(dict(source=source,issues=objections,added=added,last=added[-1]))
            if len(seq)<len(kinds):
                run["notice"]="剩余调用次数有限，已缩短讨论，由主编核对其余问题。"
            return
    run["notice"]="没有额外讨论额度，保留最终交付，分歧交由主编核验。"
    rounds.append(dict(source=source,issues=objections,added=[]))
