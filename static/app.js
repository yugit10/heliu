'use strict'
const $ = s => document.querySelector(s)
const el = (tag, cls='', value='') => {
  const e=document.createElement(tag)
  e.className=cls
  e.textContent=value
  return e
}
const icons={
  folder:'M3 6q0-2 2-2h5l2 3h7q2 0 2 2v9q0 2-2 2H5q-2 0-2-2Z M3 10h18',
  gear:'M10 2h4l.7 2.7 2.1 1.2 2.6-.7 2 3.5-2 2V13l2 2.1-2 3.5-2.7-.6-2 1.2L14 22h-4l-.7-2.8-2.1-1.2-2.6.6-2-3.5 2-2.1v-2.3l-2-2 2-3.5 2.6.7 2.1-1.2zM15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0',
  plus:'M12 5v14M5 12h14', close:'m6 6 12 12M6 18 18 6',
  users:'M15 20v-2a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v2M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0M16 4q6 3 0 7M18 14q4 1 3 6',
  plug:'m14 4 6 6M18 2l-3 3M22 6l-3 3M3 21l5-5M5 13l6 6M6 14l4-4 4 4-4 4M13 5l-3 3 6 6 3-3',
  book:'M12 6C8 3 5 4 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14',
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0m-2 5 6 6', monitor:'M3 4h18v13H3zM9 21h6M12 17v4',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M9 9a3 3 0 1 1 4 3q-1 0-1 2M12 17h.01',
  panel:'M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2M9 3v18', right:'m9 6 6 6-6 6',
  arrow:'M4 12h16M14 6l6 6-6 6', chart:'M4 20V9M11 20V4M18 20v-7',calendar:'M3 5h18v16H3zM7 3v4m10-4v4M3 10h18',
  file:'M5 3h10l4 4v14H5zM14 3v5h5M9 12h6m-6 4h5', sliders:'M4 7h6m4 0h6M4 17h2m4 0h10M10 5v4h4V5zM6 15v4h4v-4z',
  copy:'M8 8h12v13H8zM4 15V4h12',download:'M4 16v5h16v-5M12 3v13m-5-5 5 5 5-5',
  stop:'M6 6h12v12H6z', trash:'M3 6h18M9 3h6M6 6l1 15h10l1-15M10 10v7m4-7v7',
  redo:'M4 10a8 8 0 1 1 1 7M4 4v6h6',check:'m4 12 5 5L20 6',down:'m6 9 6 6 6-6',
  cursor:'m4 3 6 17 2-7 7-3zM13 14l6 6', clock:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M12 6v6l4 2'
}
function icon(name) {
  const ns='http://www.w3.org/2000/svg', svg=document.createElementNS(ns,'svg'), path=document.createElementNS(ns,'path')
  svg.setAttribute('viewBox','0 0 24 24')
  svg.setAttribute('aria-hidden','true')
  svg.setAttribute('class','glyph')
  path.setAttribute('d', icons[name])
  svg.append(path)
  return svg
}
document.querySelectorAll('[data-icon]').forEach(n=>n.prepend(icon(n.dataset.icon)))
function button(label, action, glyph, cls='quiet') {
  const b=el('button',cls,label)
  b.dataset.act=action
  if(glyph)b.prepend(icon(glyph))
  return b
}
function avatar(role) {
  const face=el('span','avatar '+role)
  face.append(el('i','antenna'),el('i','head'),el('i','visor'))
  return face
}
let config,roles,current=null,runs=[],selected='',serial=0,timer,busy=false,preview,previewId=0,confirmed,debounce
const statusText={review:'待处理',done:'已完成',pending:'待执行',running:'执行中',failed:'失败',waiting:'待接力',stopped:'已停止'}
const templates=[
  '比较 3 款面向大学生的笔记工具，从学习成本、协作和数据迁移三个维度做一张对比表，给出选择建议。请单独标明需要查证的信息。',
  '给 30 名大学生设计一场 90 分钟的 AI 入门工作坊。预算为 0 元，现场网络不稳定，要求每组都能交付可展示的成果。',
  '为“不同复习间隔对记忆效果的影响”设计一项为期四周的研究。列出假设、分组方法、数据记录表和可能的偏差。'
]
function notify(msg) {
  clearTimeout(timer)
  ;(dialog.open?dialog:document.body).append($('#toast'))
  $('#toast').textContent=msg
  $('#toast').hidden=false
  timer=setTimeout(()=>$('#toast').hidden=true,3800)
}
async function api(path, data) {
  const res=await fetch('/api/'+path, data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})
  const body=await res.json()
  if(!res.ok)throw Error(body.error)
  return body
}
function defaults(){
  return Object.fromEntries(Object.entries(config.roles).map(([k,r])=>[k,{...r,provider:k==='b'?'agy':k==='a'?'deepseek':'codex'}]))
}
function provider(id){return config.providers[id]?.name||({manual:'历史接力',dsh:'DSH',example:'离线示例'}[id]||'待分配')}
function requestBody(){
  return {dispatch:config.dispatch,profiles:defaultProfiles(),extract:$('#extract').checked,compactInput:$('#compactInput').checked,staged:$('#staged').checked,accept:$('#accept').value.trim(),notes:[...noteClips.keys()],omit:[...omitted],project:space?.id,files:[...picked],remember:useMemory,goal:$('#goal').value.trim(),size:$('#size').value==='save'?'quick':$('#size').value,economy:$('#size').value==='save',roles,settings:config.settings,important:$('#important').checked}
}
async function syncPlan(){
  if(isCode()){previewId++;preview=null;return}
  const n=++previewId, obj=requestBody()
  let result
  try{result=await api('preview',{...obj,goal:obj.goal||'完整互审'})}
  catch(err){result={error:err.message}}
  if(n!==previewId)return
  preview=result
  renderSources()
  showBoard()
}
function badge(status){return el('span','badge '+status,statusText[status])}
function showBoard(){
  const team=current?.roles||roles,steps=current?.steps||preview?.steps||config.steps
  const nodes=$('#nodes'),faces=$('#faces')
  nodes.replaceChildren()
  const members=[...new Set(Object.values(steps).map(s=>s.role))], n=Object.keys(steps).length
  $('.board').classList.toggle('linear',n!==6)
  faces.replaceChildren(...members.map(avatar),el('span','',members.length+' 名成员'),icon('down'))
  $('#count').textContent=current?Object.values(steps).filter(s=>s.status==='done').length+' / '+n+' 步已完成':members.length+' 名成员 · '+n+' 个步骤'
  $('#editTeam').hidden=!!current
  $('#strategy').textContent=current?.routing?.decision?.label||(config.settings.mode==='自动'?config.strategies[config.dispatch]:config.settings.mode+'分工')
  for(const [id,s] of Object.entries(steps)){
    const r=team[s.role],node=button('','step',null,'node '+id+' '+s.status)
    node.dataset.key=id
    const row=el('div','node-row'),meta=el('div','meta')
    meta.append(el('b','',r.name),el('small','',provider(current?(s.provider||r.provider):preview?.plan?.[id])))
    row.append(avatar(s.role),meta)
    const foot=el('div','node-foot')
    foot.append(el('span','',s.title),current?badge(s.status):icon('right'))
    node.append(row,foot)
    nodes.append(node)
  }
  const legend=$('#legend')
  const route=current?.routing
  let tip=current?'点击步骤查看输入和成果':preview?.error||'正在计算分工'
  if(!current&&preview?.routing){
    tip=preview.routing.total===1?'省额度 · 只调用一次':preview.routing.group+'任务 · 最多 '+preview.routing.total+' 次调用（含替补）'
    if(!config.providers.deepseek.ready)tip+=' · 配置 DeepSeek 后启用三家协作'
    if(preview.routing.warnings?.length)tip+=' · '+preview.routing.warnings.join(' · ')
    if($('#important').checked&&preview.plan.review_a!=='claude')tip+=' · Claude 未启用，沿用常规互审'
  }
  if(route)tip=route.group+'任务 · 已发起 '+route.attempts.length+' / '+route.total+' 次调用 · 点击步骤查看详情'
  inspector()
  contextBar()
  $('#planSummary').textContent=!$('#goal').value.trim()?'输入后预估用量':preview?.error||(preview?.routing?'计划 '+n+' 步 · 最多 '+preview.routing.total+' 次'+($('#important').checked?' · 重要审阅':''):'正在预估…')
  legend.replaceChildren(icon('cursor'),el('span','',tip))
}
function render(){
  const r=current, demo=r?.id==='example'
  if(renderCode(r))return
  document.body.dataset.stage=!r?'new':r.status==='done'?'complete':'active'
  $('#page').textContent=r?(demo?'协作示例':r.status==='done'?'最终成果':'执行动态'):'新建任务'
  $('#compose').hidden=!!r
  $('#overview').hidden=!r
  $('#result').hidden=!r
  historyList()
  showBoard()
  if(!r)return
  const head=el('div','section-head')
  head.append(el('h2','',demo?'AI 工作坊策划 · 离线示例':'任务目标'),badge(r.status),el('div','spacer'))
  if(['running','waiting'].includes(r.status)) head.append(button('停止','stop','stop','outline'))
  else{
    if(['stopped','failed'].includes(r.status))head.append(button(r.blocked?'精简后继续':'继续','resume','redo','primary'))
    head.append(button('复用目标','reuse','copy','outline'))
    if(!demo){const del=button('','delete','trash','icon');del.title='删除任务';head.append(del)}
  }
  const events=r.routing?activity(r):null
  $('#overview').replaceChildren(head,el('p','goal',r.goal))
  taskExtras(r,head)
  if(!demo&&r.routing){
    if(r.status==='running'&&!r.side&&Object.values(r.steps).some(s=>s.status==='pending')){
      if(r.staged||r.pauseAfter)head.append(el('small','','阶段后暂停'))
      else head.append(localButton('本阶段后暂停',()=>update('pause'),'outline'))
    }
    if(!['running','waiting'].includes(r.status))head.append(localButton('接续新任务',()=>continueTask(r),'quiet'))
    if(r.status==='done'&&r.project)head.append(localButton('存为共享资料',async()=>{
      if(!confirm('把当前最终稿保存到本项目资料库？以后勾选后可供其他模型引用。'))return
      rememberProject(await api('projects/'+r.project+'/files',{name:'成果-'+r.id.slice(0,8)+'.md',text:chosen(r.steps.final)}))
      notify('已保存到项目资料')
    },'quiet'))
  }
  if(events)$('#overview').append(events)
  if(r.status==='done')collapseDetails(r,head)
  if(!demo&&r.status==='done'&&r.routing?.attempts?.length)$('#overview').append(reviewControl(r))
  if(r.references?.length)$('#overview').append(localButton('查看已引用的 '+r.references.length+' 条记忆',()=>showReferences(r.references,true)))
  if(r.memoryWarning)$('#overview').append(el('p','error',r.memoryWarning))
  if(r.project)$('#overview').append(el('p','hint',contextSummary(r)))
  if(r.discussion?.length||r.notice){
    const info=el('div','thread-note')
    for(const [i,d] of (r.discussion||[]).entries()){
      const line=el('div','row')
      line.append(el('b','','讨论 '+(i+1)))
      for(const k of [...d.issues,...d.added]){
        const b=button(r.steps[k].title+' · '+(r.steps[k].verdict||statusText[r.steps[k].status]),'step',null,'outline')
        b.dataset.key=k;line.append(b)
      }
      info.append(line)
    }
    if(r.notice)info.append(el('span','',r.notice))
    ($('#detailsBody')||$('#overview')).append(info)
  }
  const result=$('#result')
  result.replaceChildren()
  const pending=Object.entries(r.steps).filter(([,s])=>['waiting','failed','running'].includes(s.status))
  if(r.status==='done'||r.side){
    const bar=el('div','section-head')
    bar.append(el('h2','','最终成果'),el('div','spacer'),button('复制','copy','copy'),button('导出记录','export','download','outline'))
    if(!demo)bar.append(button('记为决策','pin','book','quiet'),button('写入笔记','writeNote','file'))
    if((r.steps.final.adopted??-1)>=0)bar.append(el('span','badge waiting','已采用重跑版本'))
    else if(r.acceptance)bar.append(el('span','badge '+(r.acceptance==='已验收'?'done':'waiting'),'主编 · '+r.acceptance))
    if(r.routing){
      const more=button('追问与版本','step','redo','outline')
      more.dataset.key='final';bar.append(more)
    }
    if(!demo)bar.append(localButton('成果工作区',()=>libraryView(),'primary'))
    const read=localButton('专注阅读',()=>reading(!document.body.classList.contains('reading')),'quiet')
    read.id='readMode';bar.append(read)
    result.append(bar,markdown(chosen(r.steps.final)))
  }else if(r.status==='stopped'){
    result.append(el('p','thread-note',r.checkpoint||'任务已停止。继续时将保留已完成的成果。'))
  }else for(const [key,s] of pending){
    const b=button('','step',null,'taskline')
    b.dataset.key=key
    b.append(badge(s.status),el('b','',s.title),el('span','',s.error||(s.status==='waiting'?'点击复制指令并粘贴回答':provider(s.provider||r.roles[s.role].provider))),icon('right'))
    result.append(b)
  }
}
function plainMarkdown(text){
  const box=el('article','paper')
  let code
  for(const line of text.split('\n')){
    if(line.startsWith('```')){
      if(code)code=null
      else{code=el('pre');box.append(code)}
      continue
    }
    if(code){code.textContent+=line+'\n';continue}
    if(!line.trim())continue
    const tag=/^#{1,6} /.test(line)?'h3':'p'
    const p=el(tag), parts=line.replace(/^#{1,6} /,'').replace(/^[-*] /,'• ').split('**')
    parts.forEach((v,i)=>p.append(i%2?el('strong','',v):document.createTextNode(v)))
    box.append(p)
  }
  return box
}
const dialog=$('#dialog'),panel=$('#panel')
function modal(title){
  $('#settings-nav').hidden=true
  dialog.classList.remove('config','wide')
  $('#dialog-title').textContent=title
  panel.replaceChildren()
  if(!dialog.open)dialog.showModal()
  panel.scrollTop=0
}
const pages={appearance:['外观与通知','monitor'],models:['模型与密钥','plug'],dispatch:['自动调度','sliders'],limits:['分工与额度','sliders'],team:['团队角色','users'],privacy:['数据与隐私','monitor'],help:['使用指南','book']}
function settingsPage(id){
  modal('设置')
  api('vault?project='+scopeId()).catch(()=>{})
  dialog.classList.add('config')
  const nav=$('#settings-nav')
  nav.hidden=false
  nav.replaceChildren()
  for(const [key,[label,glyph]] of Object.entries(pages)){
    const link=button(label,key,glyph,key===id?'chosen':'')
    if(key===id)link.setAttribute('aria-current','page')
    nav.append(link)
  }
  nav.append(el('small','','合流　v2.4.0'))
  panel.append(el('h2','subtitle',pages[id][0]))
}
function privacy(){
  settingsPage('privacy')
  panel.append(markdown('## 本机存储\n草稿、输入快照、任务和上游成果以明文存放在 .local/runs.sqlite。删除任务只影响本机的合流记录。团队配置、额度策略和反重力模型列表在 .local 目录中。\n## 密钥保护\n勾选加密保存后，只有当前 Windows 用户的本机环境可解密。可在「模型与密钥」清除。环境变量需在系统中单独管理。\n## 跨服务传递\n目标、角色和所需的上游资料会传给参与该步的服务商。调用上限为 0 的渠道不参与新任务。CLI 可能另存历史，反重力通过进程参数接收指令。\n## 额度查询\n打开应用时和每 30–60 秒查询已配置渠道的用量。只查询账户数据，不发起生成任务。'))
  const row=el('label','remember'),toggle=el('input')
  toggle.type='checkbox';toggle.checked=ui.mask
  toggle.onchange=()=>{ui.mask=toggle.checked;saveUi()}
  row.append(toggle,document.createTextNode('在顶部隐藏 DeepSeek 余额数值'))
  panel.append(row)
}
function maskAmounts(){
  const target=$('#q-deepseek')
  if(target.dataset.amount)target.textContent=ui.mask?'••••':target.dataset.amount
}
function teamForm(focus){
  settingsPage('team')
  const form=el('form')
  const top=el('p','hint','名称和职责用于所有新任务。模型偏好在「分工与额度 → 自定义」下生效，自动模式按任务类型分配。')
  form.append(top)
  for(const [id,r] of Object.entries(roles)){
    const row=el('fieldset','member')
    const head=el('div','row')
    const name=el('input'),providerSelect=el('select'),brief=el('textarea')
    name.name=id+'-name';name.value=r.name;name.required=true;name.maxLength=16
    providerSelect.name=id+'-provider'
    for(const [key,p] of Object.entries(config.providers)){
      if(key==='claude')continue
      const option=new Option(p.name+(p.ready?'':key==='deepseek'?' · 待配置':' · 未安装'),key)
      providerSelect.append(option)
    }
    providerSelect.value=r.provider
    brief.name=id+'-brief';brief.value=r.brief;brief.maxLength=500;brief.required=true;brief.rows=2
    for(const [node,label] of [[name,'名称'],[providerSelect,'接入'],[brief,'职责']])node.setAttribute('aria-label',id+label)
    head.append(avatar(id),name,providerSelect)
    row.append(head,brief)
    form.append(row)
  }
  const bar=el('div','bottom')
  const reset=button('恢复默认','reset')
  reset.type='button'
  const save=el('button','primary','保存团队')
  bar.append(reset,el('div','spacer'),save)
  form.append(bar)
  form.onsubmit=async e=>{
    e.preventDefault()
    const next=defaults()
    for(const [id,r] of Object.entries(next)){
      for(const k of Object.keys(r)){
        r[k]=form.elements[id+'-'+k].value.trim()
        if(!r[k])return notify('请完整填写角色信息')
      }
    }
    try{await api('team',space?{project:space.id,roles:next}:next)}catch(err){notify(err.message);return}
    roles=next
    if(space)space.roles=next;else globalTeam=next
    dialog.close();await syncPlan();notify('团队已保存，下次发起任务时生效')
  }
  panel.append(form)
  if(focus)form.elements[focus+'-provider'].focus()
}
function models(){
  settingsPage('models')
  panel.append(catalogPanel(localButton('型号与思考强度',editProfiles)))
  panel.append(el('p','hint','只使用自动渠道。CLI 按本机登录调用，DeepSeek 使用独立的官方密钥。'))
  for(const [key,p] of Object.entries(config.providers)){
    const line=el('div','row')
    line.append(el('b','',p.name),el('span','badge '+(p.ready?'done':'pending'),key==='deepseek'?(p.ready?'已配置':'待配置'):p.ready?'已检测到':'未检测到'))
    const note=el('p','hint',p.note)
    if(['agy','claude'].includes(key)){
      line.dataset.providerStatus=key
      note.dataset.providerModel=key
    }
    panel.append(line,note)
    if(key==='deepseek'){
      const bar=el('div','row'),input=el('input')
      input.id='secret';input.type='password';input.autocomplete='off';input.placeholder='粘贴 DeepSeek 官方 API 密钥'
      bar.append(input,button('保存','applyKey',null,'primary'))
      if(p.ready)bar.append(button('清除','clearKey'))
      const remember=el('label','remember'),box=el('input')
      box.type='checkbox';box.id='remember';box.checked=true
      remember.append(box,document.createTextNode('用当前 Windows 账号加密保存在本机'))
      panel.append(bar,remember)
    }
  }
  const options=el('div','row')
  options.append(button('三家联调','trial','check','outline'),el('small','hint','联调会实际调用模型'))
  panel.append(options)
}
function help(){
  settingsPage('help')
  panel.append(markdown('## 1　连接模型\nCodex 与反重力沿用本机登录。在「模型与密钥」保存 DeepSeek 官方 API 密钥，可选 Windows 本机加密。点击「刷新模型」读取反重力 CLI 和 Codex 本机型号列表。\n## 2　设置分工\n通用任务默认由 Codex 规划并汇总，DeepSeek 做分析，Gemini 写方案，执行双方互审。自动模式按关键词识别开发与写作，也可直接指定策略。重要审阅只有在检测到 Claude、上限为 1 且勾选时才启用。\n## 3　控制用量\n每次发起任务前可预览分工。额度以合流发起的步骤次数计算，实际计费按服务商规则。失败、替补、停止后重新发起都计入上限，继续同一个任务不会重置额度。\n## 4　跟踪结果\n展开 Agent 活动查看每次调用。任务完成后点击步骤，可给原稿评分、追问或重跑单步并比较版本。每次追加都需确认，占用原任务次数。异常时自动避开失败渠道，预算不足时停止。已完成的任务可导出 Markdown。\n## 5　本地工程\n点击「打开文件夹」，选择可共享的文本，按需勾选可写文件。切换到「AI 自动分工」，由 Codex 或 Gemini 用一次调用生成分工和共同约定。可勾选「规划后先确认」。每组最多执行一次，也可选「并行分工 · 手动」自行指定文件。展开「执行过程」查看渠道事件和模型返回的思路摘要。请选入测试和依赖文件，核对分工和验证命令。所有组完成后统一验证，验证通过才能写入。单模型模式下，预览后由一个模型连续工作，可授权额度不足时自动交接。暂停后可核对下一轮完整输入。修改保存在本地 Git 快照，查看差异并确认后才写入。可从「从 Codex 导入」选择本机会话，核对长期记忆后保存。勾选「引用项目记忆」会在任务预览中列出摘录。选择「按需探索工程」可授权额外的只读文件。\n## 6　型号与验证\n在工程输入框下方选择型号与思考强度。F2 → 模型与密钥可保存偏好。选择验证预设，或在暂停后打开隔离终端运行 Python 和 Node 命令。只对可信代码启用验证。日志默认留在本机。\n## 数据范围\n工程模式会将所选文件全文或节选和进度发送给授权渠道。目标、角色分工和相应上游成果会发送到所选和替补服务商。任务保存在本机，CLI 也可能保留历史。请不要将密钥或敏感资料写在任务里。'))
}
let spent=0
const finance={low:'降频线（%）',reserve:'保留线（%）',taskCny:'DeepSeek 每项预算（元）',dayCny:'DeepSeek 每日预算（元）'}
function limits(){
  settingsPage('limits')
  const mode=el('select'),total=el('select')
  mode.id='mode';total.id='total'
  for(const name of ['自动','通用','开发','写作','自定义'])mode.append(new Option(name+'分工',name))
  for(const n of [12,11,10,9,8,7,6])total.append(new Option('总计最多 '+n+' 次',String(n)))
  mode.value=config.settings.mode;total.value=config.settings.total
  const bar=el('div','row')
  const rounds=el('select')
  rounds.id='rounds'
  for(const n of [0,1,2])rounds.append(new Option(n?'讨论至多 '+n+' 轮':'关闭讨论',String(n)))
  rounds.value=config.settings.rounds
  bar.append(mode,total,rounds)
  const tip=el('p','hint')
  mode.onchange=()=>tip.textContent={
    自动:'使用「自动调度」中的 '+config.strategies[config.dispatch]+'，结合上限与交叉审查安排分工。',
    通用:'优先由 Codex 规划和汇总，DeepSeek 分析约束，Gemini 编写方案。',
    开发:'优先把技术方案与定稿交给 Codex，DeepSeek 梳理约束，Gemini 复核两份结果。',
    写作:'优先由 Gemini 起草和定稿，DeepSeek 整理材料，Codex 核对要求。',
    自定义:'按「团队成员」中的角色偏好分配。受额度和交叉审查独立性约束，最终分工以预览为准。'
  }[mode.value]
  mode.onchange()
  const adapt=el('input'),learn=el('label','remember')
  adapt.id='adaptive';adapt.type='checkbox';adapt.checked=config.settings.adapt!==false
  learn.append(adapt,el('span','','自动模式参考本工作区历史表现'))
  panel.append(bar,tip,learn,el('b','','每个任务的调用上限'))
  for(const [k,p] of Object.entries(config.providers)){
    const row=el('label','summary-row'),cap=el('input','cap')
    cap.type='number';cap.min=0;cap.max=k==='claude'?1:8;cap.value=config.settings.limits[k];cap.id='cap-'+k
    row.append(el('span','',p.name+(p.ready?'':' · 暂不可用')),cap)
    panel.append(row)
  }
  for(const [k,name] of Object.entries(finance)){
    const row=el('label','summary-row'),v=el('input','cap')
    v.type='number';v.step='0.01';v.min=0;v.id='money-'+k;v.value=config.settings[k]
    row.append(el('span','',name),v);panel.append(row)
  }
  panel.append(el('p','hint','低于降频线减少分配，低于保留线只用于重要任务。单项上限含失败、替补、追问、重跑和讨论。选「关闭讨论」可保留互审并取消追加轮次。Claude 需启用重要审阅。DeepSeek 按高峰价预留，今日估算及未结算预留 ¥'+spent.toFixed(4)+'，请以官方账单为准。'),button('保存策略','saveLimits',null,'primary'))
}
async function stepDetail(key){
  if(current?.dev)return codeStep(key)
  const r=current,s=r.steps[key],member=r.roles[s.role]
  selected=key
  modal(s.title+' · '+member.name)
  const row=el('div','row')
  row.append(avatar(s.role),el('b','',provider(s.provider||member.provider)),badge(s.status))
  panel.append(row,el('p','hint',member.brief))
  if(s.status==='running'||s.activity?.length)panel.append(el('p','hint liveTrace',s.activity?.map(a=>a.note).join(' → ')||'等待渠道响应'))
  if(s.verdict)panel.append(el('p','hint','审阅意见 · '+s.verdict))
  if(s.error)panel.append(el('p','error',s.error))
  for(const old of s.previous||[])panel.append(el('p','hint','曾指派给 '+provider(old.provider)+'　'+old.error))
  if(!r.routing&&(s.status==='waiting'||s.status==='failed')){
    const bar=el('div','row'), select=el('select')
    select.id='target'
    for(const [id,p] of Object.entries(config.providers)){
      if(id!=='claude'&&p.ready&&id!==(s.provider||member.provider))select.append(new Option(p.name,id))
    }
    bar.append(select,button('改派此步','reroute',null,'outline'))
    if(select.options.length)panel.append(bar)
  }
  if(s.needs.length)panel.append(el('p','hint','接收自　'+s.needs.map(k=>r.steps[k].title).join('、')))
  if(s.output&&r.routing)stepTools(r,key)
  if(s.output)panel.append(button('复制成果','copyStep','copy'),markdown(s.output))
  if(s.status==='pending')panel.append(el('p','hint','上游完成后自动开始。'))
  if(r.id==='example'||s.status==='pending')return
  const data=await api('runs/'+r.id+'/prompt/'+key)
  if(current?.id!==r.id||selected!==key||!dialog.open)return
  const details=el('details')
  details.append(el('summary','',s.inputCopy?'查看本轮指令':'按当前规则重建指令'),el('pre','',data.prompt))
  if(s.status==='waiting'){
    const copy=button('复制指令','copyPrompt','copy','outline')
    copy.onclick=()=>copyText(data.prompt)
    const reply=el('textarea','reply')
    reply.placeholder='将聊天应用返回的成果粘贴在这里…'
    reply.maxLength=60000
    reply.rows=8
    panel.append(copy,details,reply,button('提交并继续','submit','arrow','primary'))
  }else panel.append(details)
}
async function copyText(value){
  try{await navigator.clipboard.writeText(value);notify('已复制')}
  catch{modal('请手动复制');const area=el('textarea','reply');area.rows=12;area.value=value;panel.append(area);area.select()}
}
function download(){
  const text=['# 任务目标',current.goal,...Object.values(current.steps).flatMap(s=>{
    const r=current.roles[s.role]
    return ['## '+s.title+' · '+r.name+' · '+provider(s.provider||r.provider),chosen(s)]
  })].join('\n\n')
  const a=el('a')
  a.href=URL.createObjectURL(new Blob([text],{type:'text/markdown;charset=utf-8'}))
  a.download='合流-'+current.id.slice(0,8)+'.md';a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
function navigate(r){
  reading(false)
  serial++
  $('#workflow').open=false
  document.body.classList.remove('peek')
  dialog.close()
  current=r
  if(!r)syncPlan()
  document.body.classList.remove('expanded')
  render()
  window.scrollTo(0,0)
}
async function update(action,data={}){
  const r=await api('runs/'+current.id+'/'+action,data)
  navigate(action==='delete'?null:r)
  await refresh()
}
async function confirmStart(trial=false){
  const obj=requestBody()
  if(trial){
    if(!config.providers.deepseek.ready)return notify('请先保存 DeepSeek 官方密钥')
    obj.compactInput=false;obj.staged=false;obj.accept='';obj.files=[];obj.notes=[];obj.remember=false;obj.roles=defaults();obj.size='full';obj.economy=false;obj.important=false
    obj.goal='三家自动联调 · 24 人分为 4 组，线下读书会只有 30 分钟，无网且不能花钱。原方案是 5 分钟签到、12 分钟在线视频、每组展示 4 分钟、3 分钟总结。算清超时量，给出离线且每组都能展示的 30 分钟安排和验收条件。只使用文字，每步不超过 180 字。'
    obj.settings={...config.settings,rounds:0,mode:'通用',limits:{codex:2,agy:2,deepseek:2,claude:0},total:6}
  }
  if(!obj.goal){$('#goal').focus();notify('先写下你想完成的任务');return}
  const data=await api('preview',obj)
  const {plan,routing,steps:planned,sources,memoryUsed,references,digest}=data
  confirmed={...obj,plan,trial,digest}
  modal(trial?'确认三家联调':'确认协作 · '+routing.group+'任务')
  if(routing.decision)panel.append(decisionNote(routing.decision,plan.final))
  if(space||sources.length)panel.append(el('p','hint','项目 · '+[space?.name||'个人工作区',memoryUsed?'包含记忆':'不含记忆',...sources].join(' / ')))
  if(obj.notes.length)panel.append(el('p','hint','已选择 '+obj.notes.length+' 段 Obsidian 摘录。'))
  if(references.length){
    const details=el('details')
    details.append(el('summary','','发送 '+references.length+' 条已确认记忆'))
    for(const m of references)details.append(el('p','hint',m.kind+' · '+m.text))
    panel.append(details)
  }
  if(trial)panel.append(el('p','hint','用虚构读书会题目执行全流程，不使用 Claude。仅此次采用下列独立限额，不自动重试。'))
  for(const [key,cap] of Object.entries(routing.allowed)){
    const steps=Object.keys(plan).filter(k=>plan[k]===key)
    const row=el('div','summary-row')
    row.append(el('b','',obj.profiles[key]?profileName(key,obj.profiles):provider(key)),el('span','',steps.map(k=>planned[k].title).join('、')||'仅作替补'),el('small','',steps.length+' / '+cap+' 次'))
    panel.append(row)
  }
  confirmContext(obj,data)
  learningExplanation(routing)
  if(obj.accept)panel.append(el('p','hint','验收条件　'+obj.accept))
  if(obj.important)panel.append(el('p','thread-note','已选择重要审阅，可能使用预留额度。'))
  if(routing.total===1)panel.append(el('p','thread-note','省额度模式 · 仅一次调用，不自动替补。'))
  if(routing.shape==='full'){
    const spare=Math.max(0,Math.min(routing.total,Object.values(routing.allowed).reduce((n,v)=>n+v,0))-6)
    panel.append(el('p','thread-note',routing.rounds&&spare?'基础流程 6 步，讨论与替补共用剩余 '+spare+' 次。讨论最多 '+routing.rounds+' 轮，重复争议提前结束。':'完整互审 6 步，不追加讨论。'))
  }
  if(!config.providers.deepseek.ready)panel.append(el('p','hint','未配置 DeepSeek 密钥，本次不使用 DeepSeek。'))
  panel.append(el('p','hint','本次最多 '+routing.total+' 次，含讨论与自动替补。目标和上游资料会传给上述服务。'+(routing.allowed.deepseek?'DeepSeek API 按实际用量计费。':'')),button('确认开始','confirm','arrow','primary'))
}
async function act(b){
  const action=b.dataset.act
  if(b.dataset.template){dialog.close();navigate(null);$('#goal').value=templates[+b.dataset.template];scheduleDraft();await syncPlan();$('#goal').focus();return}
  if(action!=='menu')document.body.classList.remove('expanded')
  switch(action){
    case 'performance':await performancePage();break
    case 'dispatch':dispatchPage();break
    case 'delegations':await delegationPage();break
    case 'board':taskBoard();break
    case 'appearance':appearance();break
    case 'folder':openFolder();break
    case 'importCodex':await importCodex();break
    case 'sources':sourceMenu();break
    case 'samples':sampleMenu();break
    case 'inspector':toggleInspector();break
    case 'trends':await stats('7');break
    case 'stats':await stats();break
    case 'space':projectForm();break
    case 'library':library();break
    case 'editSpace':projectForm(true);break
    case 'vault':await vaultPanel();break
    case 'writeNote':await vaultPanel(current);break
    case 'memories':await memories();break
    case 'pin':memoryForm(null,current);break
    case 'menu':if(matchMedia('(max-width: 850px)').matches)document.body.classList.toggle('expanded');else{ui.compact=!ui.compact;saveUi()}break
    case 'search':palette();break
    case 'help':help();break
    case 'models':case 'settings':models();break
    case 'trial':await confirmStart(true);break
    case 'privacy':privacy();break
    case 'applyKey':case 'clearKey':{
      if(action==='clearKey'&&!confirm('清除合流保存的 DeepSeek 密钥？已提交的调用不受影响。'))return
      const key=action==='clearKey'?'':$('#secret').value.trim()
      if(!key&&action==='applyKey')return notify('请输入 API 密钥')
      config.providers=await api('key',{key,save:$('#remember').checked})
      models();loadQuota('deepseek');await syncPlan();notify(key?'密钥已设置，正在查询余额':'已清除本机保存的密钥');break
    }
    case 'quotaDetail':quotaDetail(b.dataset.id);break
    case 'refreshQuota':refreshQuotas();break
    case 'limits':limits();break
    case 'saveLimits':{
      const limits={}
      for(const k of Object.keys(config.providers))limits[k]=Number($('#cap-'+k).value)
      const moneySettings=Object.fromEntries(Object.keys(finance).map(k=>[k,Number($('#money-'+k).value)]))
      config.settings=await api('settings',{project:space?.id,...moneySettings,adapt:$('#adaptive').checked,rounds:Number($('#rounds').value),mode:$('#mode').value,total:Number($('#total').value),limits})
      if(space)space.settings=config.settings;else globalSettings=config.settings
      dialog.close();await syncPlan();notify('分工策略已保存');break
    }
    case 'team':teamForm();break
    case 'inbox':{
      modal('待处理')
      for(const task of runs.filter(r=>!r.archived&&r.attention&&(r.project||null)===(space?.id||null))){
        const item=button('','open',null,'taskline')
        item.dataset.id=task.id
        item.append(badge(task.attention),el('span','',task.goal),icon('right'))
        panel.append(item)
      }
      if(!panel.children.length)panel.append(el('p','hint','没有待接力或需要重试的任务。'))
      break
    }
    case 'reroute':{
      const target=$('#target').value
      if(confirm('此步将交给 '+provider(target)+'，继续后会自动调度后续步骤，可能产生费用。确认改派？'))await update('reroute',{key:selected,provider:target})
      break
    }
    case 'reset':{
      const saved=roles;roles=defaults();teamForm();roles=saved;break
    }
    case 'close':dialog.close();break
    case 'new':navigate(null);$('#goal').focus();break
    case 'reuse':$('#goal').value=current.goal;scheduleDraft();navigate(null);$('#goal').focus();break
    case 'example':navigate(config.example);break
    case 'open':navigate(await api('runs/'+b.dataset.id));break
    case 'step':if(current)await stepDetail(b.dataset.key);else teamForm((preview?.steps||config.steps)[b.dataset.key].role);break
    case 'start':if(isCode())await previewCode();else await confirmStart();break
    case 'confirm':{
      const created=await api('runs',confirmed)
      if(!confirmed.trial){$('#goal').value='';$('#accept').value='';noteClips.clear();picked.clear();omitted.clear();useMemory=true;await flushDraft()}
      navigate(created);await refresh();break
    }
    case 'stop':await update(action);break
    case 'resume':if(!current.blocked||confirm('精简共享资料与上游成果后重试，保留原有调用计数。可能产生费用，继续吗？'))await update(action);break
    case 'delete':if(confirm('删除此任务及所有步骤记录？'))await update('delete');break
    case 'copy':await copyText(chosen(current.steps.final));break
    case 'copyStep':await copyText(current.steps[selected].output);break
    case 'export':download();break
    case 'submit':await update('submit',{key:selected,output:$('.reply').value});break
  }
}
async function refresh(){
  const token=serial
  const list=await api('runs')
  if(token!==serial)return
  checkAlerts(list);runs=list;historyList();refreshBoard()
  updateQuotas()
  if(current&&(['running','waiting'].includes(current.status)||current.contextPending?.length)){
    const next=await api('runs/'+current.id)
    if(token!==serial)return
    const progress=next.activityRevision!==current.activityRevision
    const changed=next.dev?.version!==current.dev?.version||next.pauseAfter!==current.pauseAfter||next.status!==current.status||Object.keys(next.steps).some(k=>next.steps[k].status!==current.steps[k]?.status||current.steps[k]?.provider!==next.steps[k].provider)
    const refreshContext=dialog.open&&panel.querySelector('[data-context-panel]')?.dataset.contextPanel
    const updatedWindow=JSON.stringify(current.contextPending)!==JSON.stringify(next.contextPending)
    if(changed||progress){
      const refreshStep=dialog.open&&$('#dialog-title').textContent.startsWith(next.steps[selected]?.title+' ·')&&(current.side||current.steps[selected]?.status!==next.steps[selected].status)
      current=next
      if(changed)render()
      else if(next.dev)$('#codeView .processFeed')?.replaceWith(processFeed(next))
      if(progress&&updatedWindow)contextBar()
      if(progress&&dialog.open&&next.steps[selected]&&panel.querySelector('.liveTrace')){
        panel.querySelector('.liveTrace').textContent=next.steps[selected].activity?.map(a=>a.note).join(' → ')||'等待渠道响应'
        const info=panel.querySelector('.liveApproach')
        if(info&&next.steps[selected].approach){
          info.hidden=false
          info.querySelector('.approach').textContent=next.steps[selected].approach
        }
      }

      if(refreshStep)await stepDetail(selected)
    }else if(updatedWindow){
      current=next;contextBar()
    }
    if(refreshContext&&(changed||updatedWindow))contextPanel(next,refreshContext,true)
  }
  if($('#events')&&current?.routing&&current.status==='running')fillEvents($('#events'),current)
  $('#connection').classList.remove('offline');$('#connection').textContent='服务在线'
}
let modelRefresh=null,nextModelCheck=0,catalogDiff=null
function catalogPanel(other){
  const box=el('section','catalogBox'),row=el('div','row wrap'),info=el('div','catalogInfo')
  info.setAttribute('aria-live','polite')
  const refresh=localButton('刷新模型',()=>syncCatalog(true),'outline catalogRefresh')
  refresh.prepend(icon('redo'))
  row.append(refresh)
  if(other)row.append(other)
  box.append(row,info,el('small','hint','每 30 分钟检查反重力和 Codex 本机列表 · 不发起生成 · DeepSeek 按内置配置提供'))
  paintCatalog(box)
  return box
}
function paintCatalog(box){
  if(!box)return
  const info=box.querySelector('.catalogInfo'),refresh=box.querySelector('.catalogRefresh')
  refresh.disabled=!!modelRefresh
  refresh.lastChild.textContent=modelRefresh?'正在刷新…':'刷新模型'
  const g=config.google
  info.replaceChildren(el('p','hint',g.checked?'反重力 · '+g.ids.length+' 个型号及档位 · 上次成功 '+new Date(g.checked*1000).toLocaleString():'反重力暂无成功记录'))
  if(config.modelError)info.append(el('p','error',config.modelError))
  if(catalogDiff){
    const {added,removed}=catalogDiff
    if(added.length+removed.length)info.append(detailsText('新增 '+added.length+' 项 · 移除 '+removed.length+' 项',
      [...added.map(x=>'+ '+prettyModel(x)),...removed.map(x=>'− '+prettyModel(x))].join('\n')))
    else if(!config.modelError)info.append(el('small','hint','检查完成，型号列表无变化'))
  }
}
async function syncCatalog(manual=false){
  if(modelRefresh)return modelRefresh
  if(!manual&&(!config.autoModels||Date.now()<nextModelCheck))return
  modelRefresh=(async()=>{
    const all=()=>new Set(Object.values(config.models).flatMap(x=>Object.keys(x)))
    const before=all()
    try{
      Object.assign(config,await api('google',{}))
    }catch{config.modelError='型号刷新失败，保留当前列表'}
    nextModelCheck=Date.now()+(config.modelError?5:30)*60000
    const after=all()
    catalogDiff={added:[...after].filter(x=>!before.has(x)),removed:[...before].filter(x=>!after.has(x))}
    const changed=catalogDiff.added.length+catalogDiff.removed.length>0
    if(changed){
      if(!current&&isCode())codeOptions(stateForCode())
      await syncPlan()
    }
    for(const row of panel.querySelectorAll('[data-provider-status]')){
      const id=row.dataset.providerStatus,p=config.providers[id]
      row.querySelector('.badge').replaceWith(el('span','badge '+(p.ready?'done':'pending'),p.ready?'已检测到':'未检测到'))
      panel.querySelector('[data-provider-model="'+id+'"]').textContent=p.note
    }
    panel.querySelector('.profileFields')?.dispatchEvent(new Event('catalogUpdated'))
    if(dialog.open&&panel.querySelector('[data-quota-detail="claude"]'))renderQuotaDetail('claude')
    if(manual||changed)notify(config.modelError||(changed?'可选型号已更新，已保留你的选择':'已检查型号，列表无变化'))
  })()
  paintCatalog(panel.querySelector('.catalogBox'))
  try{await modelRefresh}finally{modelRefresh=null;paintCatalog(panel.querySelector('.catalogBox'))}
}
const quotas={}, qVersion={},pendingQueries=new Set()
let nextQuota={deepseek:0,codex:0,agy:0}
async function updateQuotas(){
  const {dirty,spent:today,dispatch}=await api('changes');if(spent!==today){spent=today;inspector()}
  if(dispatch&&dispatch!==config.dispatch){
    config.dispatch=dispatch
    if(!current){if(isCode())codeOptions(stateForCode());else await syncPlan()}
    if(dialog.open&&$('#settings-nav [data-act=dispatch].chosen'))dispatchPage()
  }
  for(const id of dirty)if(!pendingQueries.has(id))loadQuota(id)
  const interval=runs.some(r=>r.status==='running')?30000:60000
  for(const id of Object.keys(nextQuota))if(Date.now()-nextQuota[id]>interval&&!pendingQueries.has(id)){loadQuota(id);break}
}
function money(b,value){
  return (b.currency==='CNY'?'¥':b.currency==='USD'?'$':b.currency+' ')+value
}
async function loadQuota(id){
  if(pendingQueries.has(id))return
  pendingQueries.add(id)
  const n=qVersion[id]=(qVersion[id]||0)+1
  const target=$('#q-'+id)
  let data
  try{data=await api('quota/'+id,{})}catch{data={error:'查询失败'}}
  if(qVersion[id]!==n)return
  pendingQueries.delete(id)
  nextQuota[id]=Date.now()
  quotas[id]=data
  // One Antigravity query supplies both groups. Never poll Claude separately.
  if(id==='agy'){
    const windows=data.claude||[]
    quotas.claude={checked:data.checked,error:data.error,windows,
      available:windows.length?windows.every(w=>w.left>0):null}
  }
  const times=Object.values(quotas).map(x=>x.checked).filter(Boolean)
  $('#q-time').textContent=times.length?new Date(Math.max(...times)*1000).toLocaleTimeString():''
  $('#q-time').title='最近一次查询 · 各渠道时间见详情'
  if(id==='deepseek'){
    target.textContent=data.error||data.balances.map(b=>money(b,b.total_balance)).join(' / ')
    target.className=data.error||data.available===false?'warn':''
    target.dataset.amount=data.balances?target.textContent:'';maskAmounts()
    target.title=data.checked?'更新于 '+new Date(data.checked*1000).toLocaleTimeString():''
  }
  drawQuotaBars()
  const open=panel.querySelector('[data-quota-detail]')?.dataset.quotaDetail
  if(dialog.open&&open&&(open===id||id==='agy'&&open==='claude'))renderQuotaDetail(open)
  if(!current)syncPlan();else inspector()
}
async function refreshQuotas(){
  const b=$('#refreshQuota')
  if(b.disabled)return
  b.disabled=true
  try{await Promise.all([...['deepseek','codex','agy'].map(loadQuota),syncCatalog(true)])}
  finally{b.disabled=false}
}
function quotaDetail(id){
  if(id==='deepseek'&&!config.providers.deepseek.ready){models();return}
  modal(provider(id)+' · 账户额度')
  const body=el('div')
  body.dataset.quotaDetail=id
  panel.append(body)
  renderQuotaDetail(id)
  panel.append(localButton('查看近七天趋势',()=>stats('7',id)),button('模型与密钥','models','plug','outline'))
}
function renderQuotaDetail(id){
  const data=quotas[id],body=panel.querySelector('[data-quota-detail]')
  body.replaceChildren()
  if(!data){body.append(el('p','hint','正在查询额度…'));return}
  if(id==='claude'){
    if(data.windows.some(w=>w.shared))body.append(el('p','thread-note','反重力中的 Claude 与 GPT 共用此额度，与 Codex 订阅分开统计。'))
    const model=config.providers.claude
    body.append(el('p','hint',!model?.ready?'反重力模型列表暂未提供 Claude，合流不会调用它。':
      config.settings.limits.claude?'已检测到 Claude，仅在勾选重要审阅且额度允许时参与。':'已检测到 Claude，当前调用上限为 0。'))
  }
  if(data.error)body.append(el('p','hint',data.error))
  else if(!data.balances&&!data.windows?.length)body.append(el('p','hint','本次查询未返回 '+provider(id)+' 额度。'))
  for(const w of data.windows||[]){
    body.append(el('b','',(w.shared?'Claude/GPT · ':'')+w.label+'剩余 '+w.left+'%'),el('p','hint',w.reset?'重置于 '+new Date(w.reset*1000).toLocaleString():'未提供重置时间'))
  }
  for(const b of data.balances||[]){
    body.append(el('b','','余额 '+money(b,b.total_balance)),el('p','hint','充值 '+money(b,b.topped_up_balance)+' · 赠送 '+money(b,b.granted_balance)))
  }
  if(data.available===false)body.append(el('p','error','当前额度不足，新任务暂时跳过此渠道。'))
  if(data.checked)body.append(el('p','hint','更新于 '+new Date(data.checked*1000).toLocaleString()+' · 执行中约 30 秒，空闲约 60 秒刷新'))
}
async function init(){
  config=await api('setup')
  roles=defaults()
  try{
    const prefs=config.team
    if(prefs&&Object.keys(roles).every(k=>config.providers[prefs[k]?.provider]))roles=prefs
  }catch{}
  document.addEventListener('click',async e=>{
    const b=e.target.closest('[data-act],[data-template]')
    if(!b||busy)return
    busy=true
    try{await act(b)}catch(err){notify(err.message)}finally{busy=false}
  })
  $('#goal').onkeydown=e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter')$('#start').click()}
  document.addEventListener('keydown',e=>{
    if((e.ctrlKey||e.metaKey)&&e.code==='KeyK'&&!busy&&!dialog.open){e.preventDefault();palette()}
    if(!dialog.open&&(e.key==='F2'||(e.ctrlKey&&(e.code==='Comma'||e.key===','||e.key==='，')))){e.preventDefault();models()}
  })
  $('#search').oninput=historyList
  $('#goal').oninput=()=>{clearTimeout(debounce);debounce=setTimeout(syncPlan,300)}
  $('#size').onchange=()=>{if($('#size').value==='save')$('#important').checked=false;syncPlan()}
  $('#important').onchange=()=>{if($('#important').checked&&$('#size').value==='save')$('#size').value='auto';syncPlan()}
  for(const id of ['extract','compactInput','staged','accept'])$('#'+id).onchange=syncPlan
  $('#accept').addEventListener('input',()=>{clearTimeout(debounce);debounce=setTimeout(syncPlan,300)})
  await restoreUi()
  await setupSpaces()
  await syncPlan()
  dialog.onclick=e=>{if(e.target===dialog)dialog.close()}
  render()
  await refresh()
  nextModelCheck=(config.google?.checked||0)*1000+30*60000
  syncCatalog()
  setInterval(()=>syncCatalog(),60000)
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)updateQuotas()})
  setInterval(()=>{if(!busy)refresh().catch(()=>{$('#connection').classList.add('offline');$('#connection').textContent='连接中断'})},2000)
}
init().catch(()=>notify('服务连接失败，请检查本地服务并刷新'))
