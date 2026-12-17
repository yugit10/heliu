'use strict'
const codeState=new Map(),normalProjects=new Set()
const isCode=()=>current?!!current.dev:!!space?.root&&!normalProjects.has(space.id)
const codeLabels={draft:'隔离中',reviewed:'只读审阅',applied:'已写入',reverted:'已回滚',discarded:'已结束',applying:'写入待恢复',undoing:'回滚待恢复'}
function choices(values,selected,label){
  const s=el('select')
  s.setAttribute('aria-label',label)
  for(const [k,name] of values)s.append(new Option(name,k))
  s.value=selected
  return s
}
function codeChoice(value,ids,label){
  return choices(ids.map(k=>[k,shortModel(k)+(config.providers[k]?.ready?'':' · 未就绪')]),value,label)
}
function rowCheck(text,checked,change){
  const label=el('label','remember'),box=el('input')
  box.type='checkbox';box.checked=checked
  box.onchange=()=>change(box.checked)
  label.append(box,document.createTextNode(text));return label
}
function openFolder(){
  modal('打开本地工程')
  const path=el('input'),row=el('div','row')
  path.id='folderPath';path.placeholder='输入本机工程文件夹的绝对路径'
  row.append(path)
  if(window.chrome?.webview)row.append(localButton('浏览…',()=>window.chrome.webview.postMessage('folder')))
  panel.append(row,el('p','hint','可打开普通文件夹或 Git 仓库。打开时只列出文件名，发送前需要选择文件并核对范围。'))
  let bind=false
  if(space&&!space.root)panel.append(rowCheck('绑定到当前项目「'+space.name+'」',false,v=>bind=v))
  panel.append(localButton('打开工程',async()=>{
    const p=await api('code/connect',{root:path.value.trim(),project:bind?space?.id:undefined})
    normalProjects.delete(p.id)
    rememberProject(p);switchSpace(p.id)
  },'primary'))
  path.focus()
}
window.chrome?.webview?.addEventListener('message',e=>{
  const path=$('#folderPath')
  if(dialog.open&&path&&typeof e.data==='string')path.value=e.data
})
function stateForCode(){
  if(!codeState.has(space.id)){
    const ids=['codex','agy','deepseek']
    const primary=space.primary||ids.find(k=>config.providers[k]?.ready&&config.settings.limits[k])||'codex'
    codeState.set(space.id,{list:[],new:[],files:new Map(),primary,follow:space.followStrategy??!space.primary,profiles:defaultProfiles(),backup:'',total:Math.min(config.settings.limits[primary]||1,4),staged:false,background:''})
  }
  return codeState.get(space.id)
}
function renderCode(r){
  const code=isCode(),head=$('#codeHead'),view=$('#codeView'),opts=$('#codeOptions')
  document.body.classList.toggle('codeMode',code)
  const goal=$('#goal')
  if(!goal.dataset.regular)goal.dataset.regular=goal.placeholder
  goal.placeholder=code?'说明要完成的修改、需要保留的行为和验收方式…':goal.dataset.regular
  head.hidden=!space?.root||!!r&&!code;view.hidden=!r?.dev;opts.hidden=!code
  head.replaceChildren();view.replaceChildren()
  $('#workflow').hidden=code
  if(!head.hidden){
    const main=el('div','row wrap')
    main.append(icon('folder'),el('b','',space.name),el('span','pathLabel',space.root),el('div','spacer'))
    if(code)main.append(localButton('项目长期记忆',()=>bookEditor(space),'quiet'),localButton('工程统计',projectReport,'quiet'))
    main.append(localButton(code?'转到通用协作':'返回工程',()=>{
      if(code)normalProjects.add(space.id);else normalProjects.delete(space.id)
      navigate(null)
    },'quiet'))
    head.append(main)
  }
  if(!code)return false
  document.body.dataset.stage='code'
  $('#page').textContent=r?'工程进度':'本地工程'
  $('#compose').hidden=!!r
  $('#overview').hidden=true;$('#result').hidden=true
  $('#contextBar').hidden=true
  historyList();inspector()
  if(r){
    contextBar()
    showSession(r,view)
  }else{
    const state=stateForCode()
    codeOptions(state)
    const recent=el('div','recentWork')
    head.append(recent)
    inspectCode(state,recent).catch(e=>{if(recent.isConnected)recent.textContent=e.message})
  }
  return true
}
async function inspectCode(state,box){
  box.textContent='正在读取工程目录…'
  const info=await api('code/inspect',{project:space.id})
  if(!box.isConnected)return
  Object.assign(state,{loaded:true,list:info.files,limited:info.limited,recent:info.recent,journal:info.journal})
  box.replaceChildren()
  const r=info.recent
  if(r){
    const open=['draft','applying','undoing'].includes(r.state)
    const entry=el('section','codeNotice'),line=el('div','row wrap')
    line.append(el('b','',open?'继续上次工程任务':'上次进度'),badge(r.status),el('small','',codeLabels[r.state]),el('div','spacer'),
      localButton(open?'打开并继续':'查看记录',async()=>navigate(await api('runs/'+r.id))))
    entry.append(line,el('p','',r.goal.slice(0,180)))
    if(r.progress)entry.append(el('p','hint',r.progress.slice(0,250)))
    if(r.next)entry.append(el('p','hint','下一步 · '+r.next))
    if(!open)entry.append(localButton('沿用进度与文件范围',()=>{
      const available=new Set(info.files.map(f=>f.name))
      state.files=new Map(r.files.filter(n=>available.has(n)).map(n=>[n,r.write.includes(n)]))
      state.new=[]
      state.background=[space.memory,'上次目标 '+r.goal,'状态 '+codeLabels[r.state],r.progress,r.next,...r.checks].filter(Boolean).join('\n').slice(0,4000)
      codeOptions(state)
      notify('已放入可编辑交接记录，请核对文件与权限')
    },'quiet'))
    box.append(entry)
  }
  codeOptions(state)
}
function codeOptions(state){
  const root=$('#codeOptions')
  root.replaceChildren()
  const files=el('div','row wrap')
  files.append(localButton('选择文件 · '+state.files.size,()=>filePicker(state),'outline selectFiles'))
  for(const [n,w] of [...state.files].slice(0,3)){
    const tag=localButton((w&&!(state.backup==='auto'&&state.readOnly)?'可写 ':'只读 ')+n.split('/').at(-1),()=>filePicker(state),'source')
    tag.title=n;files.append(tag)
  }
  if(state.files.size>3)files.append(el('small','hint','另 '+(state.files.size-3)+' 份'))
  if(!state.loaded)files.firstChild.disabled=true
  root.append(files)
  const bar=el('div','row wrap engineBar')
  const ids=['codex','agy','deepseek']
  const primary=codeChoice(state.primary,ids,'执行模型')
  const auto=state.backup==='auto',parallel=auto||state.backup==='parallel'
  if(!state.backup){
    primary.insertBefore(new Option('跟随策略 · '+config.strategies[config.dispatch],'strategy'),primary.firstChild)
    if(state.follow)primary.value='strategy'
  }
  primary.onchange=()=>{
    state.follow=primary.value==='strategy'
    if(state.follow)return codeOptions(state)
    if(state.partner===primary.value)state.partner=state.primary
    state.primary=primary.value
    if(!parallel)state.backup=''
    state.total=Math.max(1,Math.min(4,config.settings.limits[state.primary]));codeOptions(state)
  }
  const backup=choices([['','单模型持续执行'],['auto','AI 自动分工'],['parallel','并行分工 · 手动'],...ids.filter(k=>k!==state.primary).map(k=>[k,'额度不足转 '+shortModel(k)])],state.backup,'协作模式')
  backup.onchange=()=>{state.backup=backup.value;codeOptions(state)}
  if(parallel){
    bar.append(backup,el('small','hint',auto?'规划 1 次 · 各组最多执行 1 次 · 不自动重试':'每个模型各调用 1 次 · 不自动重试'))
    root.append(bar)
    parallelOptions(state,root,ids,primary)
    validationOptions(state,root)
    $('#planSummary').textContent=auto&&state.readOnly?'仅汇总审阅建议，不修改文件':'全部交付后合并验证，确认差异后写入'
    return
  }
  const ceiling=Math.max(1,Math.min(8,config.settings.total,!state.backup&&state.follow?Math.max(config.settings.limits.codex,config.settings.limits.agy):config.settings.limits[state.primary]+(config.settings.limits[state.backup]||0)))
  state.total=Math.min(ceiling,state.total)
  const count=choices(Array.from({length:ceiling},(_,i)=>[String(i+1),'最多 '+(i+1)+' 次']),String(state.total),'工程调用上限')
  count.onchange=()=>state.total=Number(count.value)
  bar.append(backup,primary,...(!state.backup&&state.follow?['codex','agy']:[state.primary]).map(k=>profileInput(k,state.profiles)),count,rowCheck('每轮暂停',state.staged,v=>state.staged=v))
  root.append(bar)
  if(state.backup){
    const backupBar=profileInput(state.backup,state.profiles,'替补')
    backupBar.prepend(el('small','hint','替补型号'));root.append(backupBar)
  }
  validationOptions(state,root)
  $('#planSummary').textContent='先在独立 Git 快照中修改，查看差异后写入'
}
function parallelOptions(state,root,ids,primary){
  const auto=state.backup==='auto'
  const others=ids.filter(k=>k!==state.primary)
  if(!others.includes(state.partner))state.partner=others[0]
  const partner=codeChoice(state.partner,others,'协作模型')
  partner.onchange=()=>{state.partner=partner.value;codeOptions(state)}
  const third=others.find(k=>k!==state.partner)
  const team=[state.primary,state.partner,...(state.third?[third]:[])]
  state.team=team
  state.notes??={}
  state.strengths??=structuredClone(config.strengths||{})
  state.owners??=new Map()
  const block=el('section','workGroups')
  if(auto)block.append(el('small','hint','只需选择共享文件和可写范围。可编辑下方能力偏好，规划模型会结合目标和文件内容决定分工。'))
  for(const [i,k] of team.entries()){
    const row=el('div','row wrap engineBar'),note=el('input')
    const fields=auto?state.strengths:state.notes
    note.placeholder=auto?'能力偏好（留空恢复默认）':'分工说明（可选）';note.maxLength=400;note.value=fields[k]||''
    note.setAttribute('aria-label',shortModel(k)+(auto?' 能力偏好':' 分工说明'))
    note.oninput=()=>fields[k]=note.value
    row.append([primary,partner,el('b','',shortModel(k))][i],profileInput(k,state.profiles),note)
    block.append(row)
  }
  const actions=el('div','row wrap engineBar')
  actions.append(rowCheck('加入 '+shortModel(third)+(third==='deepseek'?'（按量付费）':''),!!state.third,v=>{
    state.third=v;codeOptions(state)
  }),el('div','spacer'))
  block.append(actions)
  if(auto){
    const planners=team.filter(k=>k!=='deepseek'&&config.settings.limits[k]>=2)
    if(!planners.includes(state.lead))state.lead=planners.length?'strategy':null
    const lead=choices([['strategy','跟随调度策略'],...planners.map(k=>[k,shortModel(k)+' 规划'])],state.lead,'规划模型')
    lead.onchange=()=>state.lead=lead.value
    if(planners.length)actions.append(lead,rowCheck('规划后先确认',!!state.reviewPlan,v=>state.reviewPlan=v))
    else actions.append(el('small','error','Codex 或 Gemini 至少需有两次调用预算'))
    actions.append(rowCheck('只读审阅',!!state.readOnly,v=>{state.readOnly=v;codeOptions(state)}))
    block.append(el('small','hint','最多 '+(team.length+1)+' 次调用。无关文件可跳过。'+(state.readOnly?'所有选中文件仅供审阅，不运行测试。':'请一并选入测试和依赖文件。')))
    root.append(block)
    return
  }
  actions.append(localButton('均分文件',()=>{state.owners.clear();codeOptions(state)},'quiet'))
  const writable=[...state.files].filter(([,w])=>w).map(([n])=>n)
  const count=k=>writable.filter(n=>state.owners.get(n)===k).length
  for(const n of writable){
    if(!team.includes(state.owners.get(n)))state.owners.set(n,team.reduce((a,b)=>count(a)<=count(b)?a:b))
    const row=el('div','row fileSummary engineBar')
    const owner=choices(team.map(k=>[k,shortModel(k)]),state.owners.get(n),'负责 '+n)
    owner.onchange=()=>{state.owners.set(n,owner.value);codeOptions(state)}
    row.append(el('span','',n),el('div','spacer'),owner);block.append(row)
  }
  const missing=team.filter(k=>!count(k))
  block.append(el('small','hint',missing.length?'请为 '+missing.map(shortModel).join('、')+' 各分配至少一份可写文件':'共享所选文件内容，每份文件仅由指定模型修改。请一并选入测试和依赖文件。'))
  root.append(block)
}
function editBackground(state){
    modal('本次共享的项目背景')
    const area=el('textarea','reply');area.rows=10;area.maxLength=4000;area.value=state.background
    panel.append(el('p','hint','仅用于本次工程任务和你授权的接手模型。'),area)
    if(space.memory)panel.append(localButton('填入项目记忆',()=>area.value=space.memory.slice(0,4000)))
    panel.append(localButton('保存到本次任务',()=>{state.background=area.value;dialog.close();codeOptions(state)},'primary'))
}
function filePicker(state){
  modal('选择工程文件')
  dialog.classList.add('wide')
  const bar=el('div','row'),q=el('input'),list=el('div','sourceTree'),count=el('small','hint')
  q.placeholder='搜索路径或文件名'
  bar.append(q,localButton('刷新',async()=>{
    const info=await api('code/inspect',{project:space.id})
    state.list=info.files;state.limited=info.limited;draw()
  }),localButton('新增文件',()=>{
    const n=prompt('输入相对路径，父目录必须已存在，例如 src/helpers.py')?.trim().replaceAll('\\','/')
    if(!n)return
    if(state.files.size>=16||state.list.some(f=>f.name===n)||state.new.includes(n))return notify('文件已存在或已选满 16 份')
    state.new.push(n);state.files.set(n,true);q.value='';draw()
  }))
  const foot=el('div','row')
  foot.append(count,el('div','spacer'),localButton('完成选择',()=>{dialog.close();codeOptions(state)},'primary'))
  panel.append(bar,el('p','hint','最多 16 份 UTF-8 文本。默认只读，授权可写后模型才能提出修改。密钥、链接和 Git 忽略项会被过滤。'),foot,list)
  function draw(){
    const search=q.value.toLowerCase()
    const selected=[...state.files.keys()].map(name=>({name}))
    const items=[...selected,...state.list.filter(x=>!state.files.has(x.name))].filter(x=>x.name.toLowerCase().includes(search))
    count.textContent='已选 '+state.files.size+' · 可写 '+[...state.files.values()].filter(Boolean).length+' · 匹配 '+items.length+(state.limited?' · 目录过大，已截取':'')
    list.replaceChildren()
    for(const {name} of items.slice(0,120)){
      const row=el('div','row fileRow'),isNew=state.new.includes(name)
      const label=rowCheck('',state.files.has(name),v=>{
        if(v&&state.files.size>=16){notify('最多 16 份');draw();return}
        if(v)state.files.set(name,false)
        else{state.files.delete(name);state.new=state.new.filter(x=>x!==name)}
        draw();codeOptions(state)
      })
      label.firstChild.setAttribute('aria-label','选择 '+name)
      row.append(label,localButton(name+(isNew?' · 新建':''),async()=>{
        if(isNew)return notify('将新建空文件，模型可填入内容')
        const data=await api('code/file',{project:space.id,name})
        modal(name);dialog.classList.add('wide')
        panel.append(localButton('返回文件列表',()=>filePicker(state)),el('pre','codePreview',data.text))
      },'fileName'))
      if(state.files.has(name)&&!isNew)row.append(rowCheck('可写',state.files.get(name),v=>{state.files.set(name,v);draw();codeOptions(state)}))
      list.append(row)
    }
    if(items.length>120)list.append(el('p','hint','仅显示前 120 项，请缩小搜索范围'))
  }
  q.oninput=draw;draw();q.focus()
}
async function previewCode(){
  const s=stateForCode(),project=space.id
  if(s.recent&&['draft','applying','undoing'].includes(s.recent.state))return notify('请先打开上次任务，处理隔离中的修改')
  const obj={project,paths:[...s.files.keys()],write:[...s.files].filter(x=>x[1]).map(x=>x[0]),new:s.new,chain:[s.primary,s.backup].filter(Boolean),
    profiles:structuredClone(s.profiles),explore:!!s.explore,verify:s.verify||'',repair:!!s.repair,recall:!!s.recall,
    total:s.total,staged:s.staged,background:s.background,goal:$('#goal').value,criteria:$('#accept').value}
  if(!obj.goal.trim())return notify('请填写工程目标')
  if(!s.loaded)return notify('请等待目录加载完成')
  if(!obj.paths.length)return filePicker(s)
  const parallel=['auto','parallel'].includes(s.backup)
  if(s.backup==='auto'&&s.readOnly){
    if(obj.new.length)return notify('只读审阅不支持新建文件，请取消选择新文件')
    Object.assign(obj,{reviewOnly:true,write:[],verify:''})
  }
  if(parallel){
    if(!obj.verify&&!obj.reviewOnly)return notify('请选择合并后的验证命令，或勾选只读审阅')
    Object.assign(obj,{chain:s.team,explore:false,repair:false,staged:false})
  }
  if(s.backup==='auto'){
    if(!s.lead)return notify('请为 Codex 或 Gemini 设置至少两次调用预算')
    if(!obj.reviewOnly&&obj.write.length<2)return notify('请勾选至少两份可写文件，文件归属由模型分配')
    Object.assign(obj,{planner:s.lead,strengths:{...s.strengths},reviewPlan:!!s.reviewPlan,total:s.team.length+1})
  }else if(parallel){
    const jobs=s.team.map(provider=>({provider,paths:obj.write.filter(n=>s.owners.get(n)===provider),note:s.notes[provider]||''}))
    if(jobs.some(job=>!job.paths.length))return notify('每个模型至少需要一份可写文件，可点击「均分文件」')
    Object.assign(obj,{parallel:jobs,total:jobs.length})
  }
  obj.followStrategy=(!s.backup&&s.follow)||(s.backup==='auto'&&s.lead==='strategy')
  const data=await api('code/preview',obj)
  if(data.policy.decision){
    if(data.plan)obj.planner=data.plan.provider
    else obj.chain=[data.policy.decision.primary]
    obj.total=data.policy.total
  }
  if(scopeId()!==project)return
  modal('确认工程任务');dialog.classList.add('wide')
  if(data.policy.decision)panel.append(decisionNote(data.policy.decision))
  panel.append(el('h3','',obj.chain.map(k=>profileName(k,obj.profiles)).join(parallel?' + ':' → ')+' · 最多 '+obj.total+' 次调用'),
    el('p','hint',obj.reviewOnly?'各组共享所选文件与项目背景，各审阅一次。':parallel?'各组共享所选文件与项目背景，各提交一次。任一组失败则不合并。统一验证通过并确认差异后才能写入原目录。':'所有选中文件、项目背景和后续修改都可发送给以上渠道。额度不足时按顺序接续，失败也计入上限。只在你确认差异后写回原目录。'))
  if(obj.chain.includes('deepseek'))panel.append(el('p','thread-note','DeepSeek 按量付费 · 本次 ¥'+data.policy.taskCny+' / 每日 ¥'+data.policy.dayCny))
  if(obj.recall)panel.append(detailsText('本次引用的长期记忆',data.recall||'暂无可引用的记忆'))
  if(obj.explore)panel.append(el('p','thread-note','授权模型查看以下 '+data.paths.length+' 份文件的路径及内容，首轮只发送选中片段与目录。另跳过 '+data.skipped+' 份。请核对敏感信息。'),
    detailsText('核对完整授权范围',data.paths.join('\n')))
  if(parallel){
    panel.append(el('p','thread-note',obj.reviewOnly?'只读审阅 · 不接受修改，不运行命令，汇总各组建议。':obj.verify==='docs'?'合并后仅检查文档编码、空内容和冲突标记，不运行代码，不核实事实或引用。':'合并后隔离运行一次 '+verifyCommands[obj.verify]+'。只对可信代码启用，验证日志留在本机。'))
    if(data.plan){
      panel.append(el('h3','',shortModel(obj.planner)+' 规划一次，'+(obj.reviewPlan?'等待你确认后执行':'随后自动执行')),
        el('p','hint','规划模型会生成每组的任务说明和共同约定。未分到文件的模型不调用。'))
      for(const v of Object.values(data.plan.members))panel.append(el('p','fileSummary',v.name+' · '+v.strength))
      panel.append(el('p','fileSummary','允许分配 · '+(obj.reviewOnly?obj.paths:obj.write).join('、')),detailsText('查看规划模型完整输入',data.prompt))
    }
    for(const job of data.parallel||[]){
      panel.append(el('h3','',shortModel(job.provider)+' · '+job.paths.join('、')))
      if(job.note)panel.append(el('p','hint',job.note))
      const parts=job.parts.map(f=>(job.paths.includes(f.name)?'可写　':'只读　')+f.name+' · '+f.sent+' / '+f.original+' 字')
      panel.append(detailsText('查看完整输入 · '+parts.length+' 份文件',parts.join('\n')+'\n\n'+job.prompt))
    }
  }else{
    if(obj.verify)panel.append(el('p','thread-note','授权隔离运行 '+verifyCommands[obj.verify]+'。交付时自动执行，模型中途最多请求两次。'+
      (obj.repair?'交付验证失败会将末尾最多 1,200 字日志发给授权渠道，使用剩余预算修复一次。':'仅退出状态回传模型。')))
    for(const f of data.parts)panel.append(el('p','fileSummary',(obj.write.includes(f.name)?'可写　':'只读　')+f.name+' · '+f.sent+' / '+f.original+' 字'))
    panel.append(detailsText('查看首轮完整输入',data.prompt))
  }
  panel.append(localButton(obj.reviewPlan?'生成分工 · 1 次调用':'确认并执行',async()=>{
    const r=await api('code/start',{...obj,digest:data.digest})
    if(space?.id===project)Object.assign(space,{profiles:r.profiles,primary:r.dev.active,followStrategy:!!r.routing.decision})
    if(scopeId()===project){$('#goal').value='';$('#accept').value='';await flushDraft();codeState.delete(project);navigate(r)}
    await refresh()
  },'primary runCode'))
}
function showSession(r,view){
  const d=r.dev,route=r.routing,active=r.status==='running',draft=d.state==='draft'
  const bar=el('div','row wrap')
  bar.append(badge(draft&&r.status==='done'?'review':r.status),el('b','',d.plan?'AI 自动分工':d.parallel?'并行分工':shortModel(d.active)),el('span','stateName',codeLabels[d.state]),
    el('small','hint',route.attempts.length+' / '+route.total+' 次调用'),el('div','spacer'))
  if(!active&&draft&&!d.changed.length&&route.attempts.length)bar.append(el('small','hint','当前快照无改动'))
  if(active){
    if(r.pauseAfter)bar.append(el('small','hint','将在本轮后暂停'))
    else if(!d.parallel)bar.append(localButton('本轮后暂停',()=>codeAction(r,'pause')))
    bar.append(localButton('停止',()=>codeAction(r,'stop')))
  }else if(draft){
    if(d.plan?.state==='review')bar.append(localButton('确认分工并执行',()=>codeAction(r,'approvePlan',{confirm:true}),'primary approvePlan'))
    if(!d.parallel&&route.attempts.length<route.total)bar.append(localButton('继续或换模型',()=>continueCode(r),'primary resumeCode'))
    bar.append(localButton('结束且不写入',()=>{
      if(confirm('结束此任务，保留隔离记录，不更改原目录？'))return codeAction(r,'discard')
    },'quiet'))
  }
  if(d.changed.length)bar.append(localButton('查看差异 · '+d.changed.length,()=>showDiff(r),'outline showDiff'))
  if(!active&&(!d.parallel||d.changed.length)&&['draft','applied'].includes(d.state))bar.append(localButton('隔离终端',()=>runTerminal(r),'outline terminal'))
  if(!active&&d.summary)bar.append(localButton('提取到记忆',()=>bookEditor(space,null,r),'quiet'))
  if(!active&&!['draft','applying','undoing'].includes(d.state))bar.append(localButton('下一项任务',()=>{normalProjects.delete(space.id);navigate(null)},'primary'))
  view.append(bar,el('h2','devTitle',r.goal))
  if(r.criteria)view.append(el('p','hint','验收条件 · '+r.criteria))
  view.append(processFeed(r))
  if(d.plan?.summary){
    const note=el('section','codeNotice')
    note.append(el('b','',shortModel(d.plan.provider)+' 的分工方案'),el('p','',d.plan.summary),el('p','hint','共同约定 · '+d.plan.contract))
    if(d.plan.unused.length)note.append(el('p','hint','保留只读 · '+d.plan.unused.join('、')))
    view.append(note)
  }
  if(d.parallel&&(!d.plan||d.plan.summary)){
    const grid=el('div','teamProgress')
    for(const [i,job] of d.parallel.entries()){
      const key='turn'+(i+1),step=r.steps[key],card=el('section','codeNotice'),row=el('div','row wrap')
      row.append(badge(step?.status||(active||d.plan?.state==='review'?'pending':'stopped')),el('b','',shortModel(job.provider)))
      card.append(row,el('p','hint',profileName(job.provider,r.profiles)),el('div','fileSummary',job.paths.join('、')))
      if(job.note)card.append(el('p','hint',job.note))
      if(step?.commit)card.append(localButton('查看分组差异',()=>showDiff(r,key),'quiet'))
      if(step?.error)card.append(el('p','thread-note',step.error))
      grid.append(card)
    }
    view.append(grid)
  }
  if(r.checkpoint)view.append(el('p','thread-note',r.checkpoint))
  if(d.summary)view.append(el('h3','',d.reviewOnly?'审阅建议':'执行摘要'),markdown(d.summary))
  if(d.next)view.append(el('p','hint','下一步 · '+d.next))
  const files=el('section','codeNotice')
  files.append(el('b','','共享文件与本机检查'),el('p','hint',d.reviewOnly?'只读审阅 · 不运行命令':d.parallel?'统一验证 · '+verifyCommands[d.verify]:'型号设置 · '+profileName(d.active,r.profiles)))
  const latest=d.runs?.filter(t=>t.head===d.head).at(-1)
  files.append(el('p',['文档检查通过','命令成功'].includes(latest?.status)?'ok':'hint',latest?latest.status+' · '+latest.command:'此版本尚未运行验证，以下仅为静态检查。'))
  if(latest)files.append(detailsText('查看验证输出',latest.output||'无文本输出'))
  if(d.explore)files.append(detailsText('工程探索范围 · '+d.paths.length+' 份',d.paths.join('\n')))
  for(const n of d.pins||d.paths){
    const line=el('div','row fileSummary')
    line.append(el('small','',d.write.includes(n)&&!d.plan?.unused?.includes(n)?'可写':'只读'),el('span','',n),el('div','spacer'))
    const match=d.checks.find(t=>t.startsWith(n+' · '))
    line.append(el('small',match?'ok':'hint',match?match.slice(n.length+3):'未修改'))
    files.append(line)
  }
  view.append(files)
  const handoffs=d.events.filter(e=>!['progress','plan'].includes(e.kind))
  if(handoffs.length)view.append(el('h3','','交接记录'))
  for(const e of handoffs){
    const row=el('div','devEvent')
    row.append(el('small','',new Date(e.time*1000).toLocaleTimeString()),el('b','',shortModel(e.provider)),el('span','',e.note))
    view.append(row)
  }
  if(!active){
    const foot=el('div','row wrap codeFoot')
    if(r.routing?.attempts?.length)foot.append(reviewControl(r))
    if(!['draft','applying','undoing'].includes(d.state))foot.append(el('div','spacer'),localButton('删除本地任务与快照',async()=>{
      if(!confirm('永久删除该任务的输入、记录与本地 Git 快照？以后不能用合流回滚此任务。不会修改原工程或退还调用预算。'))return
      await api('code/'+r.id+'/forget',{head:d.head,confirm:true})
      navigate(null);await refresh()
    },'quiet'))
    view.append(foot)
  }
}
async function projectReport(){
  const pid=space.id,report=await api('code/report',{project:pid})
  if(space?.id!==pid)return
  modal('工程统计 · '+space.name)
  const grid=el('div','usageGrid')
  for(const [name,value] of [['工程任务',report.tasks],['标记返工',report.rework],['自动交接',report.handoffs],['手动切换',report.manual],['调用次数',Object.values(report.calls).reduce((a,b)=>a+b,0)],['DeepSeek 估算','¥'+report.spent.toFixed(4)]]){
    const cell=el('div')
    cell.append(el('small','',name),el('b','',String(value)));grid.append(cell)
  }
  panel.append(grid)
  for(const [id,n] of Object.entries(report.calls))panel.append(el('p','fileSummary',shortModel(id)+' · '+n+' 次'))
  panel.append(el('p','hint','仅统计本项目保留的工程任务。失败和停止也计入调用。返工由你标记。订阅用量以顶部账户数据为准，DeepSeek 未结算 '+report.unsettled+' 次。'))
}
function codeStep(key){
  const r=current,s=r.steps[key]
  selected=key
  modal(s.title+' · '+shortModel(s.provider||r.dev.active));dialog.classList.add('wide')
  const bar=el('div','row wrap')
  bar.append(badge(s.status))
  if(s.started){
    const time=el('small','hint',elapsedLabel(s.started,s.ended))
    if(s.status==='running')time.dataset.liveSince=s.started
    bar.append(time)
  }
  if(s.usage?.thinking_tokens!=null)bar.append(el('small','hint','渠道报告的思考 Token · '+fmt(s.usage.thinking_tokens)))
  panel.append(bar)
  if(s.status==='running'||s.activity?.length)panel.append(el('p','liveTrace hint',s.activity?.map(a=>a.note).join(' → ')||'等待渠道响应'))
  if(s.approach||s.status==='running'){
    const info=el('section','liveApproach')
    info.hidden=!s.approach
    info.append(el('h3','','模型思路摘要'),el('p','approach',s.approach||''))
    panel.append(info)
  }
  if(s.output||s.error)panel.append(el('p',s.error?'error':'',s.output||s.error))
  if(s.status==='done'&&key!=='plan')panel.append(el('p','hint',s.edited?.length?'快照改动 · '+s.edited.join('、'):'本轮未修改文件'))
  if(s.error&&['agy','claude'].includes(s.provider)&&s.status==='failed'){
    panel.append(localButton('检查连接 · 不调用模型',async()=>{
      await syncCatalog(true)
      const available=Object.keys(config.models[s.provider]||{})
      const model=s.profile?.model||s.usage?.model
      notify(config.modelError||(model&&!available.includes(model)?'当前列表未找到该型号':'型号列表读取成功，未重试任务'))
    }))
  }
  if(s.provider)panel.append(el('p','hint','本轮设置 · '+profileName(s.provider,{[s.provider]:s.profile})))
  if(s.commit&&s.edited?.length)panel.append(localButton(r.dev.parallel?'查看分组差异':'查看此轮累计差异',()=>showDiff(r,key)))
  if(s.inputCopy)panel.append(detailsText('本轮完整输入',s.inputCopy))
}
async function codeAction(r,action,data={}){
  const next=await api('code/'+r.id+'/'+action,{head:r.dev.head,...data})
  if(action==='continue'&&space?.id===r.project)Object.assign(space,{profiles:next.profiles,primary:next.dev.active})
  if(current?.id===r.id)navigate(next)
  await refresh()
}
function continueCode(r){
  modal('接续工程任务')
  const d=r.dev,route=r.routing
  const profiles=structuredClone(r.profiles||{}),options=el('div')
  const select=codeChoice(d.active,['codex','agy','deepseek'],'接手模型'),note=el('textarea','reply')
  note.rows=4;note.maxLength=600;note.placeholder='补充要求或纠正方向（可选）'
  let staged=d.staged,backup=d.chain.length>1
  panel.append(el('p','hint','沿用剩余 '+(route.total-route.attempts.length)+' 次调用。接手模型可读取本次授权范围内的最新版本与进度。'),
    select,options,el('p','',d.summary||r.goal),el('p','hint','下一步 · '+d.next),
    detailsText('核对交接内容与文件范围',[r.goal,r.criteria,d.background,...(r.steering||[]),...d.paths.map(n=>(d.write.includes(n)?'可写 ':'只读 ')+n),...d.checks].filter(Boolean).join('\n')),
    note,rowCheck('本轮后暂停',staged,v=>staged=v))
  if(d.chain.length>1)panel.append(rowCheck('额度不足时仍允许交接给原授权渠道 '+d.chain.map(shortModel).join('、'),backup,v=>backup=v))
  if(d.recall)panel.append(detailsText('本次继续引用的项目记忆',d.recall))
  if(d.verify)panel.append(el('p','hint','继续授权隔离验证 · '+verifyCommands[d.verify]+(d.repair&&!d.repaired?' · 允许分享失败日志并修复一次':'')))
  if(d.repairLog)panel.append(detailsText('接手续跑会发送的验证日志',d.repairLog))
  const msg=el('p','thread-note')
  function info(){
    msg.textContent='本次指定 '+shortModel(select.value)+(d.chain.includes(select.value)?'':'，将新增本次文件与进度的发送授权')+
      (select.value==='deepseek'||(backup&&d.chain.includes('deepseek'))?'。DeepSeek 按量付费，本次任务上限 ¥'+route.taskCny:'')
  }
  function refreshProfiles(){options.replaceChildren(profileInput(select.value,profiles,'接手'));info()}
  select.onchange=refreshProfiles;refreshProfiles()
  const preview=el('div','handoffPreview')
  note.oninput=()=>preview.replaceChildren()
  panel.append(msg,localButton('预览接手模型的完整输入',async()=>{
    const value=note.value
    const data=await api('code/'+r.id+'/handoff',{head:d.head,note:value})
    if(note.value===value)preview.replaceChildren(el('pre','codePreview',data.prompt))
  },'previewCode'),preview,localButton('确认接续',()=>codeAction(r,'continue',{provider:select.value,profiles,note:note.value,staged,backup,add:true}),'primary continueCode'))
}
async function showDiff(r,key){
  const data=await api('code/'+r.id+'/diff',{key})
  if(current?.id!==r.id)return
  modal(key?(r.dev.parallel?'分组差异 · '+shortModel(r.steps[key].provider):'此轮累计差异'):'核对工程差异');dialog.classList.add('wide')
  const d=r.dev,undo=['applied','undoing'].includes(d.state)
  panel.append(el('p','hint','起点 '+d.base.slice(0,8)+' → '+data.head.slice(0,8)+' · 绿色为新增，红色为移除。'))
  if(!key&&r.status!=='running'&&['draft','applied','applying','undoing'].includes(d.state)){
    if(d.parallel&&d.state==='draft'&&d.verifiedHead!==d.head){
      panel.append(el('p','thread-note','指定验证未通过，暂不能写入。可在隔离终端重新执行 '+verifyCommands[d.verify]))
    }else{
    const action=undo?'undo':'apply'
    const label=undo?'回滚本次写入':'应用到原目录'
    panel.append(el('p','hint',space.root+' · '+d.changed.join('、')),localButton(label,async()=>{
      if(!confirm(label+'？将检查每个文件是否被外部修改。'+(undo?'本次新建且内容未变的文件会一并移除。':'不会自动提交或推送。')))return
      await codeAction(r,action,{confirm:true})
    },'primary writeCode'))
    }
  }
  const pre=el('pre','codePreview patchView')
  for(const line of data.diff.split('\n')){
    pre.append(el('span',line.startsWith('+')?'ins':line.startsWith('-')?'del':line.startsWith('@@')?'range':'',line+'\n'))
  }
  panel.append(pre)
}
