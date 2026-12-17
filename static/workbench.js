'use strict'
const processStates=new Map()
function elapsedLabel(start,end=Date.now()/1000){
  const s=Math.max(0,Math.floor(end-start))
  return (s>=60?Math.floor(s/60)+' 分 ':'')+s%60+' 秒'
}
function activityLine(key,s,kind=''){
  const row=el('div','processRow'),top=el('div','row wrap'),live=s.status==='running'
  const duration=el('small','',elapsedLabel(s.started,s.ended))
  if(live)duration.dataset.liveSince=s.started
  const title=localButton(kind+shortModel(s.provider)+' · '+s.title,()=>stepDetail(key),'quiet')
  title.append(icon('right'))
  title.title='查看步骤、用量和完整输入'
  top.append(title,el('span',live?'working':'',s.status==='done'?'已返回':statusText[s.status]),duration)
  row.append(top)
  if(s.activity?.length){
    const track=el('div','processTrack')
    for(const a of s.activity)track.append(el('span','',a.note))
    row.append(track)
  }
  if(s.approach)row.append(el('p','approach','模型思路摘要 · '+s.approach))
  else if(s.output&&key!=='plan')row.append(el('p','approach',s.output.slice(0,240)+(s.output.length>240?'…':'')))
  if(s.edited?.length)row.append(el('p','hint','已修改快照 · '+s.edited.join('、')))
  else if(s.status==='done'&&key!=='plan')row.append(el('p','hint','本轮未修改文件'))
  if(s.error)row.append(el('p','error',s.error))
  return row
}
function processFeed(r){
  const box=el('details','processFeed'),head=el('summary'),live=r.status==='running'
  const id=r.id+'-'+r.status
  box.dataset.run=r.id
  const entries=Object.entries(r.steps).filter(([,s])=>s.started&&s.provider)
  const active=entries.filter(([,s])=>s.status==='running')
  const label=active.length?active.map(([,s])=>shortModel(s.provider)+' · '+(s.activity?.at(-1)?.note||'等待渠道响应')).join('　'):
    live?(r.dev?.changed.length&&r.dev.parallel?'正在统一验证':'正在核对渠道和预算'):'执行过程'
  const seconds=entries.reduce((sum,[,s])=>sum+Math.max(0,(s.ended||s.started)-s.started),0)
  const start=active.length?Math.min(...active.map(([,s])=>s.started)):r.created
  const time=el('small','',live?elapsedLabel(start):entries.length+' 步')
  if(live)time.dataset.liveSince=start
  if(!live&&entries.length)time.textContent=entries.length+' 步 · 调用累计 '+elapsedLabel(0,seconds)
  head.append(icon('right'),el('span',live?'working':'',label),time)
  box.append(head)
  if(!entries.length)box.append(el('p','hint','尚无模型调用记录'))
  for(const [key,s] of entries)box.append(activityLine(key,s))
  box.append(el('small','hint','活动来自渠道事件和本机操作。思路摘要由模型在答复中提供，未提供时仅显示已有记录。'))
  box.open=processStates.get(id)??live
  box.ontoggle=()=>{if(box.isConnected)processStates.set(id,box.open)}
  return box
}
setInterval(()=>{
  if(!document.hidden&&current?.status==='running'){
    for(const t of document.querySelectorAll('[data-live-since]'))t.textContent=elapsedLabel(Number(t.dataset.liveSince))
  }
},1000)
function activity(r){
  const box=el('details','activity')
  box.open=r.status==='running'||!!$('#overview .activity')?.open
  const running=r.routing.attempts.filter(a=>a.status==='running'||(!a.status&&r.steps[a.key]?.status==='running'))
  const title=el('summary','','Agent 活动　'+r.routing.attempts.length+' / '+r.routing.total+' 次 · '+(running.length?running.length+' 项执行中':'查看调用记录'))
  box.append(title)
  const list=el('div')
  list.id='events'
  box.append(list)
  fillEvents(list,r)
  return box
}
function fillEvents(list,r){
  list.replaceChildren()
  const seen=new Set()
  for(const a of [...r.routing.attempts].reverse()){
    const s=r.steps[a.key], extra=s.extras?.[a.extra], item=extra||s
    const state=a.status||(!seen.has(a.key)?item.status:'unknown')
    if(!extra)seen.add(a.key)
    const line=button('','step',null,'event')
    line.dataset.key=a.key
    const elapsed=(a.ended||item.ended||Date.now()/1000)-a.time
    const kind=extra?(extra.kind==='ask'?'追问 · ':'重跑 · '):''
    const action=state==='running'?item.activity?.at(-1)?.note:null
    line.append(el('time','',new Date(a.time*1000).toLocaleTimeString()),el('b','',provider(a.provider)),
      el('span',action?'working':'',kind+s.title+(action?' · '+action:'')),el('small','',state==='unknown'?'':Math.max(0,elapsed).toFixed(1)+' 秒'),
      state==='unknown'?el('span','','历史记录'):badge(state))
    list.append(line)
  }
}
function localButton(label,handler,cls='outline'){
  const b=el('button',cls,label)
  b.onclick=async()=>{
    if(b.disabled)return
    b.disabled=true
    try{await handler()}catch(err){notify(err.message)}finally{b.disabled=false}
  }
  return b
}
function stepTools(r,key){
  const step=r.steps[key],route=r.routing,root='steps/'+r.id+'/'+key
  const rating=el('div','row stars')
  function paint(){
    rating.replaceChildren(el('span','','成果评分'))
    for(let i=1;i<=5;i++){
      const b=localButton('★',async()=>{
        await api(root+'/rate',{stars:i});step.rating=i;paint();notify('已记录评分')
      },i<=step.rating?'lit':'')
      b.setAttribute('aria-label',i+' 星')
      rating.append(b)
    }
    rating.append(el('div','spacer'),localButton('查看原文',()=>{
      modal('原文 · '+step.title)
      panel.append(localButton('返回步骤',()=>stepDetail(key)),el('pre','',step.output))
    }))
  }
  paint()
  panel.append(rating)
  const wrap=el('section','follow')
  wrap.id='follow'
  for(const [i,item] of (step.extras||[]).entries()){
    const block=el('div','extra'),title=el('div','row')
    title.append(el('b','',item.kind==='ask'?'追问':'单步重跑'),el('span','',provider(item.provider)),badge(item.status))
    if(item.output&&item.kind==='revision')title.append(localButton('对比原版',()=>compareVersions(key,step,item)))
    if(item.output)title.append(localButton('复制',()=>copyText(item.output),'quiet'))
    block.append(title)
    if(item.note)block.append(el('p','question',item.note))
    if(item.output)block.append(markdown(item.output))
    if(item.error)block.append(el('p','error',item.error))
    wrap.append(block)
  }
  panel.append(wrap)
  if(r.side){
    wrap.append(el('p','hint','单步请求执行中，完成后自动更新。'),button('停止本次请求','stop','stop','outline'))
    return
  }
  if(r.status!=='done')return
  const select=el('select'),note=el('textarea','reply'),bar=el('div','row')
  select.setAttribute('aria-label','单步模型')
  const left=Math.min(route.total,config.settings.total)-route.attempts.length
  for(const [id,cap] of Object.entries(route.allowed)){
    const n=Math.min(cap,config.settings.limits[id])-route.attempts.filter(a=>a.provider===id).length
    if(n>0&&id!=='claude'&&!route.excluded.includes(id)&&config.providers[id]?.ready)
      select.append(new Option(provider(id)+' · 余 '+Math.min(n,left)+' 次',id))
  }
  if(!select.length||left<=0){
    wrap.append(el('p','hint','已无可用调用次数。可查看和复制成果，不会自动追加预算。'))
    return
  }
  if([...select.options].some(o=>o.value===step.provider))select.value=step.provider
  note.rows=2;note.maxLength=2000;note.id='question'
  note.placeholder='输入追问，或为单步重跑补充要求（可留空）'
  async function send(kind){
    const question=note.value.trim(),name=provider(select.value)
    if(kind==='ask'&&!question)return notify('请输入问题')
    if(!confirm('确认消耗原任务 1 次调用，将原始指令与相关资料'+(kind==='ask'?'、本步成果及近期追问':'')+'发给 '+name+'？不会重跑下游或自动重试。'+(select.value==='deepseek'?' API 按用量计费。':'')))return
    const next=await api(root+'/continue',{provider:select.value,note:question,kind,used:route.attempts.length,confirmed:true})
    if(current?.id!==r.id)return
    current=next;render()
    if(dialog.open&&wrap.isConnected)await stepDetail(key)
  }
  bar.append(select,localButton('仅重跑此步',()=>send('revision')),localButton('追问',()=>send('ask'),'primary'))
  wrap.append(el('p','hint','本任务最多还能调用 '+left+' 次。每次操作只用 1 次，保留原稿，不触发后续步骤。'),note,bar)
}
function compareVersions(key,step,item){
  modal('成果对比 · '+step.title)
  dialog.classList.add('wide')
  const grid=el('div','diff')
  const chunks=text=>text.split(/(?<=[。！？\n])/u)
  const original=chunks(step.output),revised=chunks(item.output)
  for(const [title,lines,other] of [['原版',original,revised],['重跑版',revised,original]]){
    const col=el('section'),text=el('div','paper'),counts=new Map()
    for(const s of other)counts.set(s,(counts.get(s)||0)+1)
    for(const s of lines){
      const n=counts.get(s)||0
      text.append(el(n?'span':'mark','',s))
      if(n)counts.set(s,n-1)
    }
    col.append(el('h3','',title),text);grid.append(col)
  }
  panel.append(localButton('返回步骤',()=>stepDetail(key)),el('p','hint','按句标出删减与新增内容，顺序变化不着色。'),grid)
}
async function stats(days='30',initial='calls'){
  modal('用量与质量 · '+(space?.name||'个人工作区'))
  const range=el('select')
  for(const [v,title] of [['7','近 7 天'],['30','近 30 天'],['0','全部记录']])range.append(new Option(title,v))
  range.value=days
  range.onchange=()=>stats(range.value).catch(err=>notify(err.message))
  panel.append(range)
  const [{models,daily,trend},windows]=await Promise.all([
    api('report?days='+days+'&project='+(space?.id||'')),api('quota-history')
  ])
  if(!range.isConnected)return
  const totals=Object.values(daily).reduce((sum,x)=>[sum[0]+x.estimate,sum[1]+x.held],[0,0])
  const price=n=>'¥'+(n/1e6).toFixed(4)
  panel.append(el('div','thread-note','DeepSeek 估算 '+price(totals[0])+'　未结算预留 '+price(totals[1])))
  trends(trend,daily,windows,initial)
  const table=el('table','stats'),head=el('tr')
  for(const title of ['模型','尝试','成功 / 失败','成功率','评分'])head.append(el('th','',title))
  table.append(head)
  for(const [id,x] of Object.entries(models)){
    const row=el('tr'),ok=x.done||0,bad=x.failed||0
    for(const value of [provider(id),x.calls,ok+' / '+bad,ok+bad?Math.round(100*ok/(ok+bad))+'%':'—',x.rated?(x.stars/x.rated).toFixed(1)+' ★ ('+x.rated+')':'—'])row.append(el('td','',value))
    table.append(row)
  }
  if(Object.keys(models).length)panel.append(table)
  else panel.append(el('p','hint','所选范围内暂无调用记录。'))
  panel.append(el('p','hint','成功率只统计明确成功或失败的调用。星级由你对原稿打分。只展示保留的任务，删除记录不会返还当日预算。订阅渠道不折算费用。'))
  for(const [day,x] of Object.entries(daily)){
    const row=el('div','summary-row')
    row.append(el('span','',day),el('b','',price(x.estimate)),el('span','','预留 '+price(x.held)))
    panel.append(row)
  }
  panel.append(el('p','hint','DeepSeek 使用本地用量估算，未收到用量时保留预留额。实际扣款以官方账单为准。'))
}
