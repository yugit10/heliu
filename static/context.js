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
function contextBar(){
  const bar=$('#contextBar'),r=current||preview
  bar.replaceChildren()
  bar.hidden=true
  if(!r?.steps||!r.routing||(!current&&!$('#goal').value.trim()))return
  const rows=contextRows(r)
  if(!rows.some(a=>a.inputInfo))return
  bar.hidden=false
  bar.append(el('span','',current?'上下文 · 每家最近一次':'上下文预估'))
  for(const id of ['codex','agy','deepseek','claude']){
    const group=rows.filter(a=>a.provider===id)
    if(!group.length)continue
    const a=current?group.at(-1):group[0],info=a.inputInfo
    const b=localButton('',()=>contextPanel(r,id),'contextChip')
    if(!info){
      b.textContent=shortModel(id)+' · 待调用';bar.append(b);continue
    }
    const ratio=(a.usage?.prompt_tokens??info.estimated)/info.budget
    const ring=el('i','ring')
    ring.style.setProperty('--angle',Math.min(360,ratio*360)+'deg')
    if(ratio>.85)ring.classList.add('hot')
    const pct=Math.round(ratio*100)+'%'
    b.title=r.steps[a.key].title+' · '+inputAmount(a)+' / '+fmt(info.budget)+' · 合流输入预算 '+pct
    b.append(ring,el('b','',shortModel(id)),el('span','',pct),el('small','',inputAmount(a)+(a.historic?' · 历史':shortened(a)?' · 摘录':'')))
    bar.append(b)
  }
  bar.append(el('small','','圆环为合流输入预算 · ≈ 估算'))
}
function contextPanel(r,id){
  modal(shortModel(id)+' · 上下文')
  dialog.classList.add('wide')
  panel.append(el('p','hint','每步单独组装输入，并行请求各算各的。圆环按本地输入预算计算。≈ 为本机粗估，不含客户端另加的系统指令、工具或未生成的回答。点击可查看指令。'))
  if(id==='deepseek')panel.append(el('p','hint','deepseek-flash · 官方窗口 1M token · 合流每次最多请求输出 8,192 token。'))
  for(const a of contextRows(r).filter(a=>a.provider===id).reverse()){
    const s=r.steps[a.key],info=a.inputInfo
    const block=el('section','memcard')
    block.append(el('b','',s.title+(a.extra!=null?' · 追加请求':'')+' · '+(a.planned?'计划中':statusText[a.status||'running'])))
    if(a.historic)block.append(el('p','hint','旧版未保存原指令。估算按现有规则重建，可能与当时不同。'))
    if(info){
      const count=a.usage?.prompt_tokens??info.estimated
      block.append(el('p','',inputAmount(a)+' / '+fmt(info.budget)+' · '+(info.compact?'精简':'标准')+'预算 · '+fmt(info.chars)+' 字'))
      if(id==='deepseek')block.append(el('p','hint','输入约占官方窗口 '+(count/10000).toFixed(2)+'%'))
      if(a.usage?.prompt_tokens!=null)block.append(el('p','hint','渠道回报 · 输入 '+fmt(count)+' · 输出 '+fmt(a.usage.completion_tokens||0)+' token'))
      if(a.planned&&s.needs.length)block.append(el('p','hint','上游尚未生成，预估未计入其正文。'))
      for(const part of info.parts)block.append(el('p','hint',part.name+' · '+(part.sent<part.original?'摘录 '+fmt(part.sent)+' / ':'完整 ')+fmt(part.original)+' 字'))
      const item=a.extra!=null?s.extras[a.extra]:s
      if(!a.planned&&item.started===a.time&&item.inputCopy)block.append(detailsText('查看合流组装的输入',item.inputCopy))
    }
    if(current&&!a.planned)block.append(localButton('打开步骤',()=>stepDetail(a.key),'quiet'))
    panel.append(block)
  }
  if(r.context)panel.append(detailsText('共享资料快照',r.context))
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
