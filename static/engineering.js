'use strict'
const bookFields=['目标','架构','偏好','决策','已完成','进度','问题与教训','待办']
const verifyModes=[['','手动验证'],['compile','Python 编译'],['unit','Python 单元测试'],['tests','测试 tests 目录'],['node','Node 测试']]
const verifyCommands={docs:'文档文本检查',compile:'python -m compileall -q .',unit:'python -m unittest discover -v',tests:'python -m unittest discover -s tests -v',node:'node --test --test-isolation=none'}
function prettyModel(id){
  if(!id)return ''
  if(id==='gemini-pro-orchestrator')return 'Orchestrator (Carbon)'
  const planner=id.match(/^gemini-pro-orchestrator-(.+)$/)
  if(planner)return 'Orchestrator ('+planner[1][0].toUpperCase()+planner[1].slice(1)+')'
  if(!/^(?:gemini|claude)-/.test(id))return id
  return id.replace(/(\d)-(\d)/g,'$1.$2').split('-').map(s=>s==='xhigh'?'Extra High':s[0]?.toUpperCase()+s.slice(1)).join(' ')
}
function profileName(k,p={}){
  const value=p[k]
  return [prettyModel(value?.model||config.providers[k]?.model)||(k==='deepseek'?'deepseek-flash':shortModel(k)+' 默认'),value?.effort].filter(Boolean).join(' · ')
}
function defaultProfiles(){
  return structuredClone(space?.profiles??ui.profiles??{})
}
function profileInput(k,profiles,label=''){
  const box=el('div','row wrap engineBar profilePicker')
  const name=label+shortModel(k),values=config.models[k]||{}
  const strength=val=>({none:'关闭思考',minimal:'极低',low:'低',medium:'中',high:'高',xhigh:'极高',max:'Max',ultra:'Ultra'})[val]||val
  function render(){
    box.replaceChildren()
    const old=profiles[k]||{},models=Object.keys(values)
    const split=m=>['agy','claude'].includes(k)?m?.match(/^(.*)-(low|medium|high|xhigh|max)$/):null
    const base=m=>split(m)?.[1]||m
    const ids=[...new Set(models.map(base))]
    const fallback=k==='codex'?'CLI 默认':k==='deepseek'?'deepseek-flash':config.providers[k]?.model||'渠道默认'
    const opts=[['',fallback.endsWith('默认')?fallback:prettyModel(base(fallback))+' · 默认'],...ids.map(m=>[m,prettyModel(m)])]
    if(old.model&&!models.includes(old.model))opts.push([old.model,old.model+' · 已不可用'])
    const model=choices(opts,old.model&&!models.includes(old.model)?old.model:base(old.model||''),name+' 型号')
    model.onchange=()=>{
      const match=models.filter(x=>base(x)===model.value)
      const selected=match.find(m=>m.endsWith('-medium'))||match[0]
      if(selected)profiles[k]={model:selected,effort:''}
      else delete profiles[k]
      render()
    }
    box.append(model)
    const active=old.model||config.providers[k]?.model
    if(split(active)&&models.includes(active)){
      const order=['low','medium','high','xhigh','max']
      const levels=models.filter(m=>split(m)&&base(m)===base(active)).sort((a,b)=>order.indexOf(split(a)[2])-order.indexOf(split(b)[2]))
      const pick=choices(levels.map(m=>[m,strength(split(m)[2])+' · '+split(m)[2]]),active,name+' 思考强度')
      pick.onchange=()=>{profiles[k]={model:pick.value,effort:''};render()}
      box.append(pick)
    }else if(values[old.model||fallback]?.length){
      const pick=choices([['','默认强度'],...values[old.model||fallback].map(x=>[x,strength(x)+' · '+x])],old.effort||'',name+' 思考强度')
      pick.onchange=()=>{profiles[k]={model:old.model||fallback,effort:pick.value};render()}
      box.append(pick)
    }
    if(k==='codex'&&config.codexDefault?.model&&!old.model){
      const use=localButton('沿用本机设置',()=>{profiles[k]={...config.codexDefault};render()},'quiet')
      use.title=profileName(k,{[k]:config.codexDefault});box.append(use)
    }
  }
  render()
  return box
}
function editProfiles(){
  modal('型号与思考强度')
  const prefs=defaultProfiles(),pid=space?.id
  panel.append(catalogPanel())
  panel.append(el('p','hint',(pid?'保存到项目「'+space.name+'」':'保存到个人工作区')+'，下次发起任务生效。型号与强度以本机列表为准，账号可能另有限制。'))
  const fields=el('div','profileFields')
  function draw(){
    fields.replaceChildren()
    for(const k of ['codex','agy','deepseek','claude']){
      if(k==='claude'&&!config.providers.claude.ready&&!prefs[k])continue
      fields.append(el('h3','',shortModel(k)),profileInput(k,prefs))
      if(k==='claude')fields.append(el('small','hint','仅用于通用协作的重要审阅，当前调用上限 '+config.settings.limits.claude+' 次。'))
    }
  }
  fields.addEventListener('catalogUpdated',draw)
  panel.append(fields);draw()
  panel.append(el('p','thread-note','DeepSeek Pro 按更高单价预留费用。切换型号不会调整预算上限。'),
    localButton('保存偏好',async()=>{
      if(pid){
        const p=await api('code/preferences',{project:pid,profiles:prefs})
        rememberProject(p)
        if(codeState.has(pid))codeState.get(pid).profiles=prefs
      }else{ui.profiles=prefs;await saveUi()}
      dialog.close();render();await syncPlan()
    },'primary'))
}
async function importCodex(){
  modal('从 Codex 导入')
  dialog.classList.add('wide')
  const info=el('p','hint','正在读取本机 Codex 会话索引…')
  panel.append(info)
  const rows=await api('code/sessions',{})
  if(!info.isConnected)return
  if(!rows.length){info.textContent='没有找到兼容的 Codex 本机会话。仍可打开文件夹，手动填写项目记忆。';return}
  const paths=[...new Set(rows.map(x=>x.root))]
  const pick=choices(paths.map(x=>[x,x]),paths.includes(space?.root)?space.root:paths[0],'Codex 工程目录')
  const list=el('div','sourceTree importList'),set=new Set()
  info.textContent='发现 '+paths.length+' 个目录 · 仅读取所选会话的用户消息和最终答复。原始记录留在 Codex。'
  function draw(){
    set.clear();list.replaceChildren()
    for(const x of rows.filter(r=>r.root===pick.value)){
      const option=rowCheck(x.title,false,yes=>yes?set.add(x.id):set.delete(x.id))
      option.append(el('small','hint',new Date(x.time*1000).toLocaleDateString()))
      list.append(option)
    }
  }
  pick.onchange=draw;draw()
  panel.append(pick,list,localButton('提取并预览',async()=>{
    const ids=[...set]
    if(!ids.length||ids.length>5)return notify('请选择 1–5 条会话')
    const draft=await api('code/extract',{ids})
    if(!list.isConnected)return
    const p=projectList.find(x=>x.root?.toLowerCase()===draft.root.toLowerCase())
    bookEditor(p,{...draft,ids})
  },'primary extractSessions'))
}
function bookEditor(p,draft=null,run=null){
  const previous=p?.book||{},editors={}
  modal(draft?'核对 Codex 交接记录':'项目长期记忆 · '+p.name)
  dialog.classList.add('wide')
  const state=codeState.get(p?.id)
  const suggestions=draft?.sections||{}
  if(draft){
    panel.append(el('p','hint',draft.root+' · 按关键词整理，可能遗漏或误分类。请检查敏感信息。仅保存下方编辑过的栏目，不发送给模型。'),
      el('p','thread-note',(draft.partial?'已截取部分内容。':'')+'每条会话最多取末尾 32 MB 中最近 60 段可用消息，每段最多 3,200 字。'),
      detailsText('查看提取的 '+draft.messages.length+' 段原文',draft.messages.map(m=>(m.role==='user'?'你':'Codex')+' · '+m.text).join('\n\n')))
  }else{
    panel.append(el('p','hint','核对并编辑长期事实。新任务可勾选引用，发送前可预览。已写入的任务自动加入进度，回滚后移除。'))
    if(p.bookTime)panel.append(el('small','hint',p.bookSource+' · '+new Date(p.bookTime*1000).toLocaleString()))
    if(run)Object.assign(suggestions,{'进度':run.dev.summary,'待办':run.dev.next})
  }
  const grid=el('div','bookGrid')
  for(const k of bookFields){
    const field=el('label','bookField'),area=el('textarea','reply')
    area.maxLength=2000;area.rows=3;area.setAttribute('aria-label','长期记忆 · '+k)
    const a=previous[k]||'',b=suggestions[k]||''
    area.value=a
    if(b&&!a.includes(b)){
      const merged=[a,b].filter(Boolean).join('\n')
      if(merged.length<=2000)area.value=merged
      else field.append(detailsText('合并后超过 2,000 字，展开后手动取舍',b))
    }
    editors[k]=area;field.prepend(el('b','',k));field.append(area);grid.append(field)
  }
  panel.append(grid)
  if(!draft&&state?.journal?.length)panel.append(detailsText('已写入的工程进度 · 最近 '+state.journal.length+' 项',state.journal.map(j=>j.goal+'\n'+j.summary+'\n'+j.next).join('\n\n')))
  panel.append(localButton(draft?'保存记忆并打开工程':'保存项目记忆',async()=>{
    const book=Object.fromEntries(bookFields.map(k=>[k,editors[k].value.trim()]))
    const saved=await api('code/'+(draft?'import':'book'),draft?
      {root:draft.root,ids:draft.ids,book,previous,confirm:true}:{project:p.id,book,previous})
    rememberProject(saved);dialog.close()
    if(draft){normalProjects.delete(saved.id);switchSpace(saved.id)}
    else if(!current&&state)codeOptions(state)
    notify('项目记忆已保存，后续任务可选择引用')
  },'primary saveBook'))
}
function validationOptions(state,root){
  const opts=el('div','row wrap runOptions')
  const parallel=['parallel','auto'].includes(state.backup)
  opts.append(rowCheck('引用项目记忆',!!state.recall,v=>state.recall=v))
  if(!parallel)opts.append(rowCheck('按需探索工程',!!state.explore,v=>state.explore=v))
  if(!parallel&&state.verify==='docs')state.verify=''
  const checks=choices(parallel?[['','选择合并后验证…'],['docs','文档文本检查'],...verifyModes.slice(1)]:verifyModes,state.verify||'','隔离验证')
  checks.onchange=()=>{state.verify=checks.value;state.repair=false;codeOptions(state)}
  if(state.backup!=='auto'||!state.readOnly)opts.append(checks)
  if(!parallel&&state.verify)opts.append(rowCheck('失败时分享日志并修复一次',!!state.repair,v=>state.repair=v))
  opts.append(localButton('项目背景与交接记录 · '+state.background.length+' 字',()=>editBackground(state),'quiet'))
  root.append(opts)
}
function runTerminal(r){
  modal('隔离终端 · '+r.dev.head.slice(0,8))
  dialog.classList.add('wide')
  panel.append(el('p','hint','仅在本次授权文件的临时副本中执行。使用 Windows AppContainer，不授予网络能力。可运行 Python 标准库或本机 Node 脚本，不能调用系统 Shell。最长 45 秒。'))
  const bar=el('div','row wrap'),cmd=el('input'),msg=el('p','hint')
  cmd.value=verifyCommands[r.dev.verify]||verifyCommands.unit
  cmd.setAttribute('aria-label','隔离命令')
  for(const [k,label] of verifyModes.slice(1))bar.append(localButton(label,()=>cmd.value=verifyCommands[k],'quiet'))
  const results=el('div')
  const draw=items=>{
    results.replaceChildren()
    for(const v of [...items].reverse()){
      const block=detailsText(v.head.slice(0,8)+' · '+v.status+' · '+v.seconds+' 秒 · '+v.command,v.output||'没有文本输出')
      block.open=!results.children.length;results.append(block)
    }
  }
  draw(r.dev.runs||[])
  panel.append(bar,cmd,el('p','hint','输出保留在本机，接手模型仅收到当前版本的退出状态。'),localButton('运行命令',async()=>{
    const value=cmd.value.trim()
    if(!confirm('在隔离副本运行以下命令？\n'+value))return
    msg.textContent='正在执行…'
    try{
      const next=await api('code/'+r.id+'/verify',{head:r.dev.head,command:value,confirm:true})
      if(current?.id===r.id){current=next;render()}
      draw(next.dev.runs);msg.textContent=next.dev.runs.at(-1).status
    }finally{if(msg.textContent==='正在执行…')msg.textContent=''}
  },'primary runTerminal'),msg,results)
}
