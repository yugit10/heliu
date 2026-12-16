'use strict'
function chosen(step){
  return step.extras?.[step.adopted]?.output||step.output
}
function libraryView(key='final',idx=null){
  const r=current,items=Object.entries(r.steps).filter(([,s])=>s.output)
  const step=r.steps[key]
  if(idx===null)idx=step.adopted??-1
  const text=idx===-1?step.output:step.extras[idx].output
  modal('成果工作区')
  dialog.classList.add('wide')
  const tabs=el('div','row wrap tabs')
  for(const [id,s] of items)tabs.append(localButton(s.title,()=>libraryView(id),id===key?'source':'quiet'))
  const versions=el('select'),bar=el('div','row wrap')
  versions.setAttribute('aria-label','成果版本')
  for(const [i,x] of [[-1,step],...(step.extras||[]).entries()]){
    if(i!==-1&&(x.kind!=='revision'||x.status!=='done'))continue
    versions.append(new Option((i===-1?'原稿':'重跑 '+(i+1))+((step.adopted??-1)===i?' · 使用中':''),i))
  }
  versions.value=idx
  versions.onchange=()=>libraryView(key,+versions.value)
  bar.append(versions)
  if((step.adopted??-1)!==idx)bar.append(localButton('采用此版',async()=>{
    current=await api('steps/'+r.id+'/'+key+'/adopt',{index:idx})
    render();libraryView(key,idx);notify('已切换展示和导出版本，下游步骤保持原样')
  },'primary'))
  const other=el('select')
  other.setAttribute('aria-label','对照成果')
  other.append(new Option('对照其他成果…',''))
  for(const [id,s] of items)if(id!==key)other.append(new Option(s.title,id))
  if(idx!==-1)other.append(new Option('原稿',key))
  const reader=el('div','reader'),article=markdown(text)
  reader.append(article)
  other.onchange=()=>{
    reader.replaceChildren(article);reader.classList.toggle('split',!!other.value)
    if(other.value)reader.append(markdown(other.value===key?step.output:chosen(r.steps[other.value])))
  }
  if(other.length>1)bar.append(other)
  const controls=el('div','row wrap controls')
  controls.append(localButton('复制',()=>copyText(text)),
    localButton('Markdown',()=>saveFile(step.title+'.md',text,'text/markdown')),
    localButton('Word',()=>{
      const a=el('a');a.href='/api/word/'+r.id+'/'+key+'/'+(idx+1);a.download=step.title+'.docx';a.click()
    }),
    localButton('打印 / PDF',()=>{
      const copy=article.cloneNode(true);copy.id='printing';document.body.append(copy)
      dialog.close()
      const restore=()=>{copy.remove();if(!dialog.open)dialog.showModal()}
      window.addEventListener('afterprint',restore,{once:true})
      window.print()
      if(copy.isConnected)restore()
    }))
  const tools=el('div')
  if(r.routing&&r.status==='done')controls.append(localButton('选区修改',()=>{
    tools.replaceChildren()
    const raw=el('textarea','reply'),note=el('input'),model=el('select'),row=el('div','row wrap')
    raw.rows=10;raw.readOnly=true;raw.value=text;raw.id='selectionText'
    note.placeholder='仅改这段，例如精简到 50 字';note.maxLength=2000
    const p=r.routing
    for(const [id,cap] of Object.entries(p.allowed)){
      if(id!=='claude'&&config.providers[id]?.ready&&!p.excluded.includes(id)&&p.attempts.filter(x=>x.provider===id).length<Math.min(cap,config.settings.limits[id]))
        model.append(new Option(provider(id),id))
    }
    if(!model.length||p.attempts.length>=Math.min(p.total,config.settings.total)){
      tools.append(el('p','hint','没有剩余调用次数，仍可对比与导出。'));return
    }
    const send=localButton('修改选区',async()=>{
      const start=Array.from(raw.value.slice(0,raw.selectionStart)).length,end=Array.from(raw.value.slice(0,raw.selectionEnd)).length
      if(end===start||!note.value.trim())return notify('请先在原文中选中文字，并填写修改要求')
      if(!confirm('将所选片段与修改要求发给 '+provider(model.value)+'，使用原任务 1 次调用并另存为新版本。确认继续？'))return
      const next=await api('steps/'+r.id+'/'+key+'/continue',{confirmed:true,used:p.attempts.length,provider:model.value,note:note.value,kind:'revision',selection:[idx,start,end]})
      navigate(next);await stepDetail(key)
    },'primary')
    row.append(model,send)
    tools.append(el('p','hint','在下方原文选中要修改的段落，未选部分会保留。最多 8000 字。'),raw,note,row)
  }))
  panel.append(tabs,bar,controls,tools,reader)
}
function taskExtras(r,head){
  if(r.criteria)$('#overview').append(el('p','thread-note','验收条件　'+r.criteria))
  for(const note of r.steering||[])$('#overview').append(el('p','thread-note','追加要求　'+note))
  if(r.routing&&!r.side&&['running','failed','stopped'].includes(r.status)&&Object.values(r.steps).some(s=>['pending','failed','stopped'].includes(s.status))){
    head.append(localButton('补充要求',()=>{
      modal('调整后续工作')
      const t=el('textarea','reply')
      t.rows=5;t.maxLength=600
      panel.append(el('p','hint','只影响尚未发出的步骤，不撤回已有请求，不增加预算。'),t,localButton('保存补充',()=>update('steer',{note:t.value}),'primary'))
    }))
  }
}
function learningExplanation(p){
  if(p.mode!=='自动'||!p.adapt)return
  const details=el('details'),kinds={plan:'拆解',work:'执行',review:'互审',final:'定稿',revise:'修订',judge:'裁决',reply:'回应'}
  const data=Object.entries(p.history||{})
  details.append(el('summary','',data.length?'查看历史分工依据':'同类样本不足，沿用默认分工'))
  for(const [stage,models] of data)for(const [name,x] of Object.entries(models)){
    details.append(el('p','hint',(kinds[stage]||stage)+' · '+provider(name)+' · '+x.samples+' 次 · 成功 '+Math.round(x.success*100)+'% · 均耗时 '+x.seconds.toFixed(1)+' 秒 · 重跑 '+x.changes+' 次'+(x.rating?' · '+x.rating.toFixed(1)+' 星':'')+(x.cost?' · 平均 '+yuan(x.cost):'')+' · 权重调整 '+x.score))
  }
  details.append(el('p','hint','仅看当前工作区同类任务，每类步骤至少 5 次明确结果，评分至少 3 条才使用。额度限制始终优先。'))
  panel.append(details)
}
function trends(trend,daily){
  const grid=el('div','trend'),dates=[]
  for(let i=6;i>=0;i--){
    const d=new Date();d.setDate(d.getDate()-i)
    dates.push([d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-'))
  }
  const max=Math.max(1,...dates.map(day=>trend[day]||0))
  for(const day of dates){
    const cell=el('div'),bar=el('i')
    bar.style.height=3+48*(trend[day]||0)/max+'px'
    cell.append(el('b','',trend[day]||0),bar,el('small','',day.slice(5)))
    cell.title='DS 估算 '+yuan((daily[day]?.estimate||0)/1e6)
    grid.append(cell)
  }
  panel.append(el('b','','近七天调用次数'),grid)
}
