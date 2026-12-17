'use strict'

function dispatchPage(){
  settingsPage('dispatch')
  panel.append(el('p','hint','全局生效 · 手动切换，不按月份自动改变。已启动的任务沿用原分工。'))
  for(const [id,label] of Object.entries(config.strategies)){
    const active=id===config.dispatch,card=el('div','routeChoice'+(active?' selected':''))
    const body=el('div')
    body.append(el('b','',label),el('div','',id==='gpt'?'由 GPT 主导规划和定稿。Codex 对话默认自行完成，可点名委派。':'建模、算法和核心架构优先 GPT。常规开发、整理、写作优先 Gemini。'))
    const choose=localButton(active?'使用中':'切换',async()=>{
      config.dispatch=(await api('dispatch',{strategy:id})).strategy
      dispatchPage()
      if(!current){if(isCode())codeOptions(stateForCode());else await syncPlan()}
      notify('已切换为 '+label)
    },active?'quiet':'outline')
    choose.disabled=active
    card.append(body,choose);panel.append(card)
  }
  panel.append(el('p','hint','按目标关键词和可用额度选择。桌面端适用于自动分工、跟随策略的工程执行与规划。手动指定优先，最终以预览为准。'),
    el('h3','','在 Codex 中委派'),el('p','thread-note','$heliu 让 Gemini 提出测试方案，你负责实现和验收。'),
    el('p','hint','需安装合流技能。每次委派只调用一个执行者，结果由当前 GPT 核对。DeepSeek、Claude 需明确授权。'),
    button('查看委派记录','delegations','clock','outline'),button('模型表现','performance','chart','quiet'))
}
function decisionNote(d,actual){
  return el('p','thread-note',d.label+' · '+d.reason+'　'+provider(actual||d.primary)+(actual&&actual!==d.primary?' 定稿（按额度和分工调整）':' 优先'))
}
function reviewControl(r,source='desktop',after){
  const bar=el('div','row wrap firstReview'),pass=r.firstReview==='pass',redo=r.firstReview==='rework'||r.dev?.rework
  const mark=async value=>{
    const next=await api('feedback/'+r.id,{source,value})
    if(after)return after()
    if(current?.id===r.id){current=next;render()}
  }
  bar.append(el('small','','首次验收'))
  if(r.status==='done'&&r.dev?.state!=='discarded')bar.append(localButton(pass?'撤销首次通过':'首次通过',()=>mark(pass?'':'pass'),pass?'outline':'quiet'))
  bar.append(localButton(redo?'取消返工标记':'标记需要返工',()=>mark(redo?'':'rework'),redo?'outline':'quiet'))
  return bar
}
function reportNav(){
  const row=el('div','row wrap')
  row.append(button('模型表现','performance','chart','outline'),button('委派记录','delegations','clock','outline'),
    el('div','spacer'),button(config.strategies[config.dispatch],'dispatch','sliders','quiet'))
  return row
}
const percentOf=(n,m)=>m?Math.round(n/m*100)+'% · '+n+'/'+m:'—'
const timeOf=v=>v.timed?(v.elapsed/v.timed).toFixed(1)+' 秒':'—'
async function performancePage(days='30',project='*',category='',source=''){
  modal('模型表现');dialog.classList.add('wide')
  const filters=el('div','row wrap perfFilters')
  const values=[choices([['7','近 7 天'],['30','近 30 天'],['month','本月'],['0','全部时间']],days,'统计时间'),
    choices([['*','所有项目'],[scopeId(),space?.name||'个人工作区']],project,'统计项目'),
    choices([['','全部类型'],...['建模与算法','核心开发','资料与写作','日常开发','通用任务'].map(k=>[k,k])],category,'任务类型'),
    choices([['','全部来源'],['desktop','合流桌面端'],['codex','Codex 委派']],source,'任务来源')]
  for(const field of values)field.onchange=()=>performancePage(...values.map(x=>x.value)).catch(e=>notify(e.message))
  filters.append(...values);panel.append(reportNav(),filters)
  const {total:t,models,kinds,recent}=await api('performance?'+new URLSearchParams({days,project,category,source}))
  if(!filters.isConnected)return
  const cards=el('div','perfCards')
  for(const [label,value] of [['参与任务完成率',percentOf(t.finished,t.tasks)],['首次验收通过率',percentOf(t.firstPass,t.reviewed)],['标记返工',t.rework+' 项'],['平均每次调用',timeOf(t)]]){
    const box=el('div')
    box.append(el('small','',label),el('strong','',value));cards.append(box)
  }
  panel.append(cards)
  if(!t.tasks)return panel.append(el('p','hint','此范围暂无已结束任务。委派记录中可以查看正在执行的工作。'))
  function table(title,rows){
    const wrap=el('div','perfScroll'),grid=el('table','stats'),head=el('tr')
    for(const name of [title,'任务完成','首次通过','返工','调用成功','平均耗时','Token · 覆盖','费用估算'])head.append(el('th','',name))
    grid.append(head)
    for(const [name,v] of rows){
      const row=el('tr')
      for(const text of [name,percentOf(v.finished,v.tasks),percentOf(v.firstPass,v.reviewed),String(v.rework),v.done+'/'+v.calls,timeOf(v),
          v.metered?v.tokens.toLocaleString()+' · '+v.metered+'/'+v.calls:'未知',
          (v.fee?'¥'+(v.fee/1e6).toFixed(4):'—')+(v.unpriced?' · '+v.unpriced+' 未结算':'')])row.append(el('td','',text))
      grid.append(row)
    }
    wrap.append(grid);panel.append(wrap)
  }
  table('渠道与型号',models.map(m=>[[provider(m.provider),prettyModel(m.model),m.effort].filter(Boolean).join(' · '),m]))
  table('任务类型',Object.entries(kinds))
  panel.append(el('p','hint','按创建时间统计保留的任务，含停止和失败。多人协作每个型号各计一次，完成表示生成交付，首次通过只统计你的明确评价。Token 为已返回的输入与输出之和，费用只估算 DeepSeek。未计入 Codex 主对话和三家联调。'))
  const details=el('details')
  details.append(el('summary','','查看最近 '+recent.length+' 条任务'))
  for(const r of recent){
    const line=el('p','fileSummary')
    line.append(el('span','',r.kind+' · '+r.providers.map(provider).join(' / ')+' · '+r.calls+' 次 · '+(r.complete?'完成':'未完成')+' · '+({pass:'通过',rework:'返工'}[r.verdict]||'未评价')+'　'+r.title))
    if(r.source==='codex')line.append(localButton('委派详情',()=>delegationDetail(r.id),'quiet'))
    details.append(line)
  }
  panel.append(details)
}

async function delegationPage(){
  modal('Codex 委派记录');dialog.classList.add('wide')
  const nav=reportNav();panel.append(nav)
  const {items}=await api('delegations')
  if(!nav.isConnected)return
  panel.append(el('p','hint','最近 100 次 · 点击「委派记录」刷新。仅记录通过合流发出的委派，模型建议由 Codex 核验后再写入工程。'))
  if(!items.length)panel.append(el('p','thread-note','还没有委派。在已加载技能的 Codex 对话中输入「$heliu 让 Gemini 整理一份验收清单」。'))
  for(const r of items){
    const a=r.routing.attempts[0],row=el('div','routeChoice'),info=el('div')
    info.append(el('b','',r.goal.slice(0,96)),el('div','',[provider(a.provider),prettyModel(a.profile.model),new Date(r.created*1000).toLocaleString(),r.id].join(' · ')))
    row.append(info,badge(r.status),localButton('详情',()=>delegationDetail(r.id)))
    panel.append(row)
  }
}
async function delegationDetail(id){
  modal('委派详情');dialog.classList.add('wide')
  const nav=reportNav();panel.append(nav)
  const r=await api('delegations/'+id)
  if(!nav.isConnected)return
  const a=r.routing.attempts[0],u=a.usage||{}
  panel.append(el('h3','',r.goal),badge(r.status),el('p','hint',[id,provider(a.provider),prettyModel(a.profile.model),a.profile.effort,a.ended?(a.ended-a.time).toFixed(1)+' 秒':'耗时未知'].filter(Boolean).join(' · ')),
    el('p','thread-note','输入 '+(u.prompt_tokens??'未知')+'　输出 '+(u.completion_tokens??'未知')+'　缓存 '+(u.cached_tokens??'未知')+' Token'+(a.microCny!=null?'　估算 ¥'+(a.microCny/1e6).toFixed(4):'')))
  for(const v of r.activity)panel.append(el('div','fileSummary',new Date(v.time*1000).toLocaleTimeString()+'　'+v.note))
  if(r.status==='running'){
    panel.append(el('p','hint','尚未收到结果。进程异常退出时可能停留在此状态，请勿重复派发。'),localButton('刷新状态',()=>delegationDetail(id)))
    if(Date.now()-r.created*1000<660000)setTimeout(()=>{
      if(dialog.open&&nav.isConnected)delegationDetail(id).catch(e=>notify(e.message))
    },3500)
    return
  }
  if(r.coordinator){
    const c=r.coordinator
    panel.append(el('h3','','GPT 验收说明'),el('div','thread-note',c.decision),el('p','','文件更新 · '+c.files),el('p','','验证结果 · '+c.checks))
  }else if(r.output)panel.append(el('p','hint','GPT 暂未记录验收说明。'))
  panel.append(el('h3','',r.error?'失败原因':'执行者原始答复'),el('pre','workerText',r.output||r.error||'正文已清除'),reviewControl(r,'codex',()=>delegationDetail(id)))
  if(r.output||r.error)panel.append(localButton('清除本地委派正文',async()=>{
    if(!confirm('清除本条的目标、答复和 GPT 验收说明，保留编号、状态和用量，无法撤销。'))return
    await api('delegations/'+id+'/clear',{});await delegationPage()
  },'quiet'))
}
