'use strict'
const shortModel=id=>({codex:'Codex',agy:'Gemini',deepseek:'DeepSeek',claude:'Claude'})[id]||provider(id)
const fmt=n=>Number(n).toLocaleString('zh-CN')
const shortened=a=>a.inputInfo?.parts?.some(v=>v.sent<v.original)
function inputAmount(a){
  const n=a.usage?.prompt_tokens
  return (n==null?'≈'+fmt(a.inputInfo.estimated):fmt(n))+' token'
}
function detailsText(title,value){
  const d=el('details','inputCopy')
  d.append(el('summary','',title),el('pre','',value))
  return d
}
function contextRows(r){
  const rows=(r.routing?.attempts||[]).filter(a=>a.inputInfo)
  for(const [key,s] of Object.entries(r.steps)){
    const id=s.provider||r.plan?.[key]
    if(!id||(!r.plan&&rows.some(a=>a.provider===id)))continue
    rows.push({key,provider:id,inputInfo:s.inputInfo,planned:true})
  }
  return rows
}
function metrics(a,r){
  const u=a.usage||{},s=r.steps[a.key],item=a.extra!=null?s.extras?.[a.extra]:s
  const output=item?.started===a.time&&item.status==='done'&&item.kind!=='revision'?item.output:''
  const measuredInput=u.prompt_tokens!=null,measuredOutput=u.completion_tokens!=null
  const input=u.prompt_tokens??a.inputInfo.estimated
  let produced=u.completion_tokens
  if(!measuredOutput&&output){
    const ascii=(output.match(/[\x00-\x7f]/g)||[]).length
    produced=Array.from(output).length-ascii+Math.ceil(ascii/3)
  }
  const cache=u.cached_tokens??u.prompt_cache_hit_tokens
  const capacity=u.window_size||(a.provider==='deepseek'?1000000:null)
  const measured=!!capacity&&u.window_used!=null
  const used=measured?u.window_used:input+(produced??0)
  const ratio=capacity?Math.min(1,used/capacity):null
  return {input,produced,cache,capacity,used,ratio,measured,measuredInput,measuredOutput,
    pending:r.contextPending?.includes(a.time)}
}
function percent(n){
  if(n>0&&n<.0001)return '<0.01%'
  if(n<1&&n>.9999)return '>99.99%'
  return Number((n*100).toFixed(2))+'%'
}
function contextBar(){
  const bar=$('#contextBar'),r=current||preview
  bar.replaceChildren()
  bar.hidden=true
  if(!r?.steps||!r.routing||(!current&&!$('#goal').value.trim()))return
  const rows=contextRows(r)
  if(!rows.some(a=>a.inputInfo))return
  bar.hidden=false
  const caption=el('span','',current?'上下文 · ≈ 估算':'上下文预估')
  caption.title='显示各模型最近一次请求。≈ 表示估算。'
  bar.append(caption)
  for(const id of ['codex','agy','deepseek','claude']){
    const group=rows.filter(a=>a.provider===id)
    if(!group.length)continue
    const a=current?group.at(-1):group[0],info=a.inputInfo
    const b=localButton('',()=>contextPanel(r,id),'contextChip')
    b.dataset.provider=id
    if(!info){
      b.textContent=shortModel(id)+' · 待调用';bar.append(b);continue
    }
    const m=metrics(a,r),budget=m.input/info.budget
    const ratio=m.ratio??budget
    const ring=el('i','ring')
    ring.style.setProperty('--angle',Math.min(360,ratio*360)+'deg')
    if(ratio>.85)ring.classList.add('hot')
    const label=m.capacity?(m.measured?'实测 ':'≈ 估算 '):'输入预算 '+(m.measuredInput?'':'≈')
    const value=label+percent(ratio)
    b.title=r.steps[a.key].title+' · '+(m.capacity?'窗口占用 '+value+' · 剩余 '+(m.measured?'':'≈')+percent(1-ratio):'窗口未知 · '+value)+' · 输入 '+inputAmount(a)
    const summary=m.pending?'窗口查询中':m.capacity?'余 '+(m.measured?'':'≈')+percent(1-ratio):inputAmount(a)
    b.append(ring,el('b','',shortModel(id)),el('span','',value),el('small','',summary+(a.historic?' · 历史':shortened(a)?' · 摘录':'')))
    bar.append(b)
  }
}
function usageGrid(a,r){
  const m=metrics(a,r),grid=el('div','usageGrid')
  function cell(label,text,origin){
    const box=el('div')
    box.append(el('small','',label),el('b','',text),el('small','',origin))
    grid.append(box)
  }
  const pct=x=>m.capacity?(m.measured?'':'≈ ')+percent(x):'未知'
  const source=m.pending?'后台查询中':!m.capacity?'未返回窗口':m.measured?'实测换算':'估算'
  cell('窗口大小',m.capacity?fmt(m.capacity):'未知',a.usage?.window_size?'会话回报':m.capacity?'官方规格 1M':source)
  cell('当前占用',pct(m.ratio),source)
  cell('剩余空间',pct(1-m.ratio),source)
  function tokens(label,n,real){
    cell(label,n==null?'未知':(real?'':'≈ ')+fmt(n),n==null?(a.planned?'待调用':'未返回'):real?'实测':'估算')
  }
  tokens('输入 token',m.input,m.measuredInput)
  tokens('输出 token',m.produced,m.measuredOutput)
  tokens('缓存命中 token',m.cache,true)
  const section=el('div')
  section.append(grid)
  if(a.usage?.model)section.append(el('small','hint',a.usage.model))
  if(m.measured)section.append(el('p','hint','会话已用 '+fmt(m.used)+' token，剩余 '+fmt(m.capacity-m.used)+' token。'))
  else if(m.capacity)section.append(el('p','hint','估算依据为已知输入'+(m.produced==null?'':'和输出')+'与窗口大小。多轮、工具和自动压缩可能影响实际占用。'))
  else section.append(el('p','hint','窗口大小未知，圆环仅表示合流输入预算用量。'))
  return section
}
function contextPanel(r,id,refreshing=false){
  const previous=refreshing?panel.scrollTop:0
  const expanded=refreshing?[...panel.querySelectorAll('details')].map(d=>d.open):[]
  modal(shortModel(id)+' · 上下文')
  dialog.classList.add('wide')
  const intro=el('p','hint','按请求独立统计。会话窗口占用和累计输入输出可能不同，缓存命中包含在输入内。≈ 表示估算，未知表示没有可靠数据。')
  intro.dataset.contextPanel=id
  panel.append(intro)
  for(const a of contextRows(r).filter(a=>a.provider===id).reverse()){
    const s=r.steps[a.key],info=a.inputInfo
    const block=el('section','memcard')
    block.append(el('b','',s.title+(a.extra!=null?' · 追加请求':'')+' · '+(a.planned?'计划中':statusText[a.status||s.extras?.[a.extra]?.status||s.status]||'状态未知')))
    if(a.historic)block.append(el('p','hint','旧版未保存原指令。估算按现有规则重建，可能与当时不同。'))
    if(info){
      block.append(usageGrid(a,r))
      block.append(el('p','hint','合流'+(info.compact?'精简':'标准')+'输入预算 · '+inputAmount(a)+' / '+fmt(info.budget)+' · '+fmt(info.chars)+' 字'))
      if(a.planned&&s.needs.length)block.append(el('p','hint','上游尚未生成，预估未计入其正文。'))
      for(const part of info.parts)block.append(el('p','hint',part.name+' · '+(part.sent<part.original?'摘录 '+fmt(part.sent)+' / ':'完整 ')+fmt(part.original)+' 字'))
      const item=a.extra!=null?s.extras[a.extra]:s
      if(!a.planned&&item.started===a.time&&item.inputCopy)block.append(detailsText('查看合流组装的输入',item.inputCopy))
    }
    if(current&&!a.planned)block.append(localButton('打开步骤',()=>stepDetail(a.key),'quiet'))
    panel.append(block)
  }
  if(r.context)panel.append(detailsText('共享资料快照',r.context))
  if(refreshing){
    panel.querySelectorAll('details').forEach((d,i)=>{d.open=!!expanded[i]})
    panel.scrollTop=previous
  }
}
function confirmContext(obj,data){
  const {fileReport,context,steps,plan}=data
  if(context)panel.append(detailsText('查看共享资料快照 · '+Array.from(context).length+' 字',context))
  for(const f of fileReport||[])if(f.sent<f.original)panel.append(el('p','thread-note',f.name+' · 已按目标摘录 '+fmt(f.sent)+' / '+fmt(f.original)+' 字，可能遗漏细节。'))
  const d=el('details','inputCopy')
  d.append(el('summary','','逐步输入估算 · 不含尚未生成的上游成果'))
  for(const [k,s] of Object.entries(steps)){
    const info=s.inputInfo
    d.append(el('p','hint',s.title+' · '+shortModel(plan[k])+' · ≈'+fmt(info.estimated)+' / '+fmt(info.budget)+' token'))
  }
  panel.append(d)
  if(obj.compactInput||Object.values(steps).some(shortened))panel.append(el('p','thread-note','精简或超出本地预算的步骤会摘录参考资料，目标与验收条件始终保留。'))
  if(obj.staged)panel.append(el('p','hint','每阶段完成后暂停，等待你继续。'))
}
async function continueTask(r){
  const data=await api('runs/'+r.id+'/handoff')
  modal('接续为新任务')
  const goal=el('textarea','reply')
  goal.rows=14;goal.maxLength=12000
  goal.value=data.text
  panel.append(el('p','hint','这是本机生成的可编辑摘录。新任务会替换当前草稿，默认不带附件和记忆，需重新预览并确认预算。'),goal,localButton('放入新草稿',()=>{
    $('#goal').value=goal.value;$('#accept').value=r.criteria||''
    useMemory=false;picked.clear();noteClips.clear();omitted.clear()
    $('#important').checked=false;$('#size').value='auto';$('.acceptBox').open=!!r.criteria
    navigate(null);scheduleDraft();$('#goal').focus()
  },'primary'))
}
