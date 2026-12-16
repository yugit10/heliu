'use strict'
let projectList=[],space=null,globalTeam,globalSettings,picked=new Set(),useMemory=true
const drafts=new Map()
async function setupSpaces(){
  globalTeam=roles;globalSettings=config.settings
  projectList=await api('projects')
  $('#projectPick').onchange=e=>switchSpace(e.target.value)
  switchSpace(ui.project||'',true)
}
function switchSpace(id,initial=false){
  if(!initial){flushDraft();drafts.set(scopeId(),{...requestBody(),goal:$('#goal').value,accept:$('#accept').value})}
  space=projectList.find(p=>p.id===id)||null
  const menu=$('#projectPick')
  menu.replaceChildren(new Option('个人工作区',''))
  for(const p of projectList)menu.append(new Option(p.name,p.id))
  menu.value=space?.id||''
  ui.project=menu.value;if(!initial)saveUi()
  roles=space?.roles||globalTeam
  config.settings=space?.settings||globalSettings
  noteClips.clear();picked.clear();omitted.clear();preview=null;useMemory=true
  {
    const draft=drafts.get(menu.value)
    $('#accept').value=draft?.accept||''
    $('#goal').value=draft?.goal||'';$('#search').value='';$('#important').checked=!!draft?.important
    $('#size').value=draft?.economy?'save':draft?.size||'auto'
    omitted=new Set(draft?.omit||[])
    picked=new Set((draft?.files||[]).filter(k=>space?.files[k]));useMemory=draft?.remember??true
    $('#extract').checked=draft?.extract??true
    $('#compactInput').checked=!!draft?.compactInput
    $('#staged').checked=!!draft?.staged
    $('.contextOptions').open=!!(draft?.staged||draft?.compactInput||draft?.extract===false)
    $('.acceptBox').open=!!draft?.accept
    if(!initial)navigate(null)
  }
  api('vault?project='+scopeId()).catch(()=>{})
  renderSources()
}
function renderSources(){
  const box=$('#citations')
  box.replaceChildren()
  const refs=preview?.references||[]
  if(noteClips.size)box.append(button('笔记摘录 '+noteClips.size,'vault','book','source'))
  box.hidden=!noteClips.size&&!space&&!refs.length&&!omitted.size&&useMemory
  if(refs.length||omitted.size||!useMemory)box.append(localButton('引用记忆 '+refs.length,()=>showReferences(refs,false),'source'))
  if(!space)return
  box.append(button(space.name,'library','file','source'))
  if(space.memory){
    const row=el('label','remember'),b=el('input')
    b.type='checkbox';b.checked=useMemory
    b.onchange=()=>{useMemory=b.checked;syncPlan()}
    row.append(b,document.createTextNode('引用项目背景与记忆'));box.append(row)
  }
  box.append(button(picked.size?'已引用 '+picked.size+' 份资料':'选择资料','library','plus','source'))
}
function rememberProject(p){
  projectList=projectList.filter(x=>x.id!==p.id)
  projectList.push(p)
  if(space?.id!==p.id)return
  space=p
  renderSources()
  syncPlan()
}
function projectForm(edit=false,memo=''){
  const old=edit?space:null
  modal(old?'项目与记忆':'新建项目')
  const name=el('input'),notes=el('textarea','reply')
  name.placeholder='例如　科研论文 / 桌面开发';name.value=old?.name||'';name.maxLength=48
  notes.placeholder='填写项目背景、长期约束、重要决定或下次从哪里继续…'
  notes.rows=10;notes.value=[old?.memory,memo].filter(Boolean).join('\n\n')
  const save=button(old?'保存修改':'创建项目',null,null,'primary')
  delete save.dataset.act
  save.onclick=async()=>{
    save.disabled=true
    try{
      const p=await api('projects',{id:old?.id,name:name.value,memory:notes.value,roles,settings:config.settings})
      rememberProject(p)
      if(!old)switchSpace(p.id)
      else{
        $('#projectPick').selectedOptions[0].textContent=p.name
        dialog.close()
      }
      notify('项目已保存')
    }catch(e){notify(e.message)}finally{save.disabled=false}
  }
  panel.append(el('p','hint','每个项目单独保存团队、额度、任务和资料。项目记忆默认在提交时引用，发起前可以取消勾选。'),name,el('h3','','项目记忆'),notes,el('p','hint','最多 8000 字。只记下后续任务确实需要的内容。'),save)
}
function library(){
  if(!space)return projectForm()
  modal(space.name+' · 资料与记忆')
  const bar=el('div','row')
  bar.append(button('编辑项目与记忆','editSpace','sliders','outline'),el('div','spacer'),button('完成选择','close','check','primary'))
  panel.append(bar,el('p','hint memo',space.memory||'还没有记录决策或背景。'))
  const input=el('input')
  input.type='file';input.accept='.txt,.md,.csv,.json,.py,.js,.ts,.html,.css,.log,.yaml,.yml'
  input.multiple=true
  input.onchange=async()=>{
    try{
      for(const f of input.files){
        if(f.size>320000)throw Error('单个文件最多 80,000 字或 320 KB')
        const text=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer())
        rememberProject(await api('projects/'+space.id+'/files',{name:f.name,text}))
      }
      library()
    }catch(err){notify(err.message)}
  }
  panel.append(el('h3','','共享资料'),el('p','hint','导入 UTF-8 文本、Markdown、CSV 或代码。仅保存本地副本，勾选后才参与新任务。最多引用 12 份，含记忆共 16,000 字。'),input)
  for(const [id,f] of Object.entries(space.files)){
    const row=el('div','fileline'),label=el('label','remember'),ck=el('input')
    ck.type='checkbox';ck.checked=picked.has(id)
    ck.onchange=()=>{if(ck.checked)picked.add(id);else picked.delete(id);renderSources();syncPlan()}
    label.append(ck,el('span','',f.name+' · '+f.text.length+' 字'))
    const prev=el('button','quiet','预览'),drop=el('button','icon')
    prev.onclick=()=>{modal(f.name);panel.append(button('返回资料库','library'),el('pre','',f.text))}
    drop.append(icon('trash'));drop.title='移除项目中的副本'
    drop.onclick=async()=>{
      if(!confirm('移除此副本？原文件和历史任务快照会保留。'))return
      try{
        const updated=await api('projects/'+space.id+'/files',{remove:id})
        picked.delete(id);rememberProject(updated);library()
      }catch(err){notify(err.message)}
    }
    row.append(label,prev,drop);panel.append(row)
  }
}
function contextSummary(r){
  if(!r.project)return ''
  return [r.projectName,r.memoryUsed?'含项目记忆':'',...(r.sources||[])].filter(Boolean).join(' · ')
}
