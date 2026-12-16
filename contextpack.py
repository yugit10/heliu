"""Local excerpting only. The soft limits below are app settings, not vendor window sizes."""
import re

CAPS={"codex":26000,"deepseek":24000,"agy":22000,"claude":22000}


def overflow(message):
    text=message.lower()
    return any(s in text for s in ("context_length_exceeded","context window exceeded","maximum context length",
        "context window is full","exceeds the context window","prompt is too long","prompt too long",
        "input token count exceeds","context limit exceeded","too many input tokens","上下文超限","上下文窗口已满",
        "上下文长度超过","指令不超过约 3 万字","输出达到上限","单步输出超过"))


def estimate(text):
    # Rough mixed-language estimate, intentionally independent of billing.
    ascii_count=len(re.findall(r"[\x00-\x7f]",text))
    return len(text)-ascii_count+(ascii_count+2)//3


def excerpt(text,limit,query):
    if len(text)<=limit:return text
    from memory import tokens
    if limit<100:return "〔已省略〕"[:max(0,limit)]
    width=min(480,max(32,(limit-45)//3))
    wanted=tokens(query)
    blocks=[text[i:i+width] for i in range(0,len(text),width)]
    scores=[len(wanted & tokens(b)) for b in blocks]
    best=max(range(len(blocks)),key=scores.__getitem__)
    priority=[best,0,len(blocks)-1]+sorted(range(len(blocks)),key=lambda i:-scores[i])
    selected={}
    for i in dict.fromkeys(priority):
        block=f"〔第{i*width+1}字起〕"+blocks[i]
        if len(block)+1<=limit:
            selected[i]=block
            limit-=len(block)+1
        if limit<20:break
    return "\n".join(selected[i] for i in sorted(selected))


def distribute(lengths,available):
    sizes=[0]*len(lengths)
    for n,i in enumerate(sorted(range(len(lengths)),key=lengths.__getitem__)):
        sizes[i]=min(lengths[i],max(0,available)//(len(lengths)-n))
        available-=sizes[i]
    return sizes


def shared(snapshot,obj,goal):
    files=snapshot.pop("sharedFiles",[])
    if not files:return
    context=snapshot.get("context","")
    headers=["\n\n资料《"+f["name"]+"》\n" for f in files]
    remaining=min(16000,19000-len(goal))-len(context)-sum(map(len,headers))
    lengths=[len(f["text"]) for f in files]
    sizes=distribute(lengths,remaining)
    if sizes!=lengths and obj.get("extract") is not True:
        raise ValueError("资料超出输入预算。请开启「长文件按目标摘录」或减少引用。")
    report=[]
    for f,header,n in zip(files,headers,sizes):
        if n<min(200,len(f["text"])):raise ValueError("可用篇幅不足，请减少文件或记忆")
        part=excerpt(f["text"],n,goal+"\n"+snapshot.get("criteria",""))
        context+=header+part
        report.append(dict(name=f["name"],original=len(f["text"]),sent=len(part)))
    snapshot.update(context=context.strip(),fileReport=report)


def describe(prompt,provider,compact=False,parts=None):
    return dict(chars=len(prompt),estimated=estimate(prompt),budget=CAPS.get(provider,24000)//(2 if compact else 1),
                compact=compact,parts=parts or [])


def pack(run,key,render):
    step=run["steps"][key]
    provider=step.get("provider") or run["roles"][step["role"]]["provider"]
    compact=bool(run.get("compactInput"))
    cap=CAPS.get(provider,24000)//(2 if compact else 1)
    query="\n".join([run["goal"],run.get("criteria",""),*run.get("steering",[])[:step.get("steeringCount",0)]])
    records=[run["steps"][k] for k in step["needs"]]
    values=[run.get("context","")]+[r["output"] for r in records]
    titles=["共享资料"]+[r["title"] for r in records]
    fixed=render("","")
    headroom=max(0,min(27600-len(fixed),cap-estimate(fixed))-sum(len(t)+10 for t in titles))
    # Reserve room for every dependency, then give priority to the approved snapshot.
    upstream=sum(min(650,len(s)) for s in values[1:])
    first=min(len(values[0]),max(headroom//2,headroom-upstream))
    sizes=[first]+distribute([len(s) for s in values[1:]],headroom-first)
    parts=[excerpt(s,n,query) for s,n in zip(values,sizes)]
    inputs="\n\n".join(f"【{t}】\n{p or '〔待提供〕'}" for t,p in zip(titles[1:],parts[1:]))
    prompt=render(parts[0],inputs)
    report=[dict(name=t,original=len(s),sent=len(p)) for t,s,p in zip(titles,values,parts) if s]
    return prompt,describe(prompt,provider,compact,report)
