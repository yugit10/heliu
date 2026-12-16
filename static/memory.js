'use strict'
let omitted=new Set()
const kinds=['偏好','项目知识','决策','经验','任务进度','临时']
const states=['用户确认','实际验证','待确认','模型推测','存在争议','已过期','已否决','已归档','回收站']
const scopeId=()=>space?.id||''
function dropdown(values,v,label){
  const s=el('select')
  s.setAttribute('aria-label',label)
  for(const k of values)s.append(new Option(k,k))
  s.value=v
  return s
}
function saveFile(name,content,type){
  const a=el('a')
  a.href=URL.createObjectURL(new Blob([content],{type}))
  a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)
}
async function memories(){
  modal('记忆中心 · '+(space?.name||'个人工作区'))
  dialog.classList.add('wide')
  const project=scopeId(),top=el('div','row wrap')
  panel.append(top)
  const rows=await api('memory?project='+project)
  if(!top.isConnected||scopeId()!==project)return
  const input=el('input'),list=el('div','memlist'),filters=el('div','row filters')
  input.placeholder='搜索内容、来源或主题'
  const kind=dropdown(['所有类型',...kinds],'所有类型','记忆类别')
  const status=dropdown(['全部记录','待审核',...states],'全部记录','记忆状态')
  const importer=el('input');importer.type='file';importer.hidden=true;importer.accept='.json'
  importer.onchange=async()=>{
    try{
      if(!importer.files.length)return
      if(importer.files[0].size>1000000)throw Error('文件超过 1 MB')
      const items=JSON.parse(await importer.files[0].text())
      const r=await api('memory/import',{project,items})
      await memories();notify('已导入 '+r.count+' 条待确认记忆')
    }catch(e){notify(e.message)}
  }
  const pending=m=>['待确认','模型推测','存在争议'].includes(m.status)
  top.append(localButton('新建记忆',()=>memoryForm(),'primary'),
    localButton('待审核 '+rows.filter(pending).length,()=>{status.value='待审核';draw()}),
    el('div','spacer'),localButton('导入',()=>importer.click()),importer,
    localButton('导出 JSON',()=>saveFile('合流记忆.json',JSON.stringify(rows.filter(m=>m.status!=='回收站'),null,2),'application/json')))
  filters.append(input,kind,status)
  panel.append(filters,el('p','hint','仅引用用户确认或实际验证的记忆。共享偏好可跨项目使用。删除的条目可从回收站恢复，历史任务保留原有快照。'),list)
  function draw(){
    list.replaceChildren()
    for(const m of rows){
      if(status.value==='全部记录'?m.status==='回收站':status.value==='待审核'?!pending(m):m.status!==status.value)continue
      if(kind.value!=='所有类型'&&m.kind!==kind.value)continue
      if(![m.text,m.topic,m.source].join(' ').toLowerCase().includes(input.value.toLowerCase()))continue
      const block=el('section','memcard'),row=el('div','row wrap')
      row.append(el('b','',m.kind+(m.scope==='*'?' · 共享':'')),el('span','badge '+(states.slice(0,2).includes(m.status)?'done':'waiting'),m.status),
        el('small','',m.source+' · '+new Date(m.updated*1000).toLocaleDateString()),el('div','spacer'))
      if(m.run&&m.origin===project)row.append(localButton('来源任务',async()=>navigate(await api('runs/'+m.run)),'quiet'))
      if(m.origin===project){
        const change=async status=>{
          const replace=[]
          if(status==='用户确认'&&m.status==='存在争议'){
            const old=rows.filter(x=>x.scope===m.scope&&x.topic===m.topic&&states.slice(0,2).includes(x.status))
            if(!confirm('以下旧记录将归档，改用当前条目？\n'+old.map(x=>x.text).join('\n')))return
            replace.push(...old.map(x=>x.id).sort())
          }
          const saved=await api('memory',{...m,status,project,replace,shared:m.scope==='*'})
          if(saved.status==='存在争议')notify('同一主题已有有效记录，请确认是否替换')
          await syncPlan();await memories()
        }
        if(pending(m))row.append(localButton('确认',()=>change('用户确认')),localButton('忽略',()=>change('已否决'),'quiet'))
        row.append(localButton('编辑',()=>memoryForm(m),'quiet'),m.status==='回收站'?localButton('恢复',()=>change('待确认')):localButton('移除',()=>change('回收站'),'quiet'))
      }
      block.append(row,el('p','',m.text))
      if(m.topic||m.expires)block.append(el('small','',[m.topic,m.expires?new Date(m.expires*1000).toLocaleString()+' 到期':''].filter(Boolean).join(' · ')))
      list.append(block)
    }
    if(!list.children.length)list.append(el('p','empty','没有符合条件的记忆。可手动添加，或从任务成果中选择「记为决策」。'))
  }
  input.oninput=kind.onchange=status.onchange=draw
  draw()
}
function memoryForm(m=null,r=null){
  modal(m?'编辑记忆':'新建记忆')
  const form=el('div','row'),text=el('textarea','reply'),topic=el('input'),date=el('input')
  text.id='memoryText';text.rows=6;text.maxLength=1600;text.placeholder='写下值得长期保留的事实、偏好或经验'
  text.value=m?.text||(r?chosen(r.steps.final).slice(0,1600):'')||''
  const kind=dropdown(kinds,m?.kind||(r?'决策':'项目知识'),'类型')
  const status=dropdown(states,m?.status||'用户确认','状态')
  topic.placeholder='主题，例如「数据库选型」';topic.value=m?.topic||'';topic.maxLength=64
  date.type='datetime-local'
  if(m?.expires){
    const d=new Date(m.expires*1000)
    date.value=new Date(+d-d.getTimezoneOffset()*60000).toISOString().slice(0,16)
  }
  const label=el('label','remember'),ck=el('input')
  ck.type='checkbox';ck.checked=m?.scope==='*'
  label.append(ck,document.createTextNode('允许其他项目引用此偏好'))
  kind.onchange=()=>{label.hidden=kind.value!=='偏好';if(label.hidden)ck.checked=false}
  kind.onchange()
  form.append(kind,status)
  const bar=el('div','row')
  bar.append(localButton('返回',()=>memories()),el('div','spacer'),localButton('保存记忆',async()=>{
    const saved=await api('memory',{id:m?.id,updated:m?.updated,fromRun:r?.id,project:scopeId(),text:text.value,topic:topic.value,
      kind:kind.value,status:status.value,expires:date.value?new Date(date.value).getTime()/1000:0,shared:ck.checked})
    await syncPlan();await memories();notify(saved.status==='存在争议'?'同一主题已有有效记录，请审核后确认替换':'已保存')
  },'primary'))
  panel.append(form,topic,text,el('p','hint',(r?'已填入成果前 1600 字，请选留需要的部分。':'')+'可选到期时间。临时记忆默认一天后失效。'),date,label,bar)
}
function showReferences(rows,readonly){
  modal(readonly?'本次使用的记忆快照':'本次记忆引用')
  const choices=new Set(omitted)
  for(const m of rows){
    const line=el('label','remember'),check=el('input')
    check.type='checkbox';check.checked=true;check.disabled=readonly
    check.onchange=()=>check.checked?choices.delete(m.id):choices.add(m.id)
    line.append(check,el('span','',m.kind+' · '+m.source+' · '+(m.reason||'已选')+'　'+m.text))
    panel.append(line)
  }
  if(readonly)return
  const bar=el('div','row wrap')
  bar.append(localButton('恢复推荐',()=>{omitted.clear();useMemory=true;dialog.close();return syncPlan()}),
    localButton('本次不引用',()=>{useMemory=false;dialog.close();return syncPlan()}),
    localButton('应用选择',()=>{omitted=choices;dialog.close();return syncPlan()},'primary'))
  panel.append(bar)
}

const noteClips=new Map()
async function vaultPanel(run=null){
  const project=scopeId()
  modal('Obsidian · '+(space?.name||'个人工作区'))
  dialog.classList.add('wide')
  const line=el('div','row'),path=el('input')
  path.disabled=true
  path.placeholder='本机知识库的文件夹路径（含 .obsidian）'
  line.append(path);panel.append(line)
  const {root,paths,linked}=await api('vault?project='+project)
  if(!line.isConnected)return
  path.value=root;path.disabled=!!root
  path.title=root||'本机 Obsidian 文件夹'
  const post=data=>api('vault',{project,...data})
  line.append(localButton(root?'断开连接':'连接文件夹',async()=>{
    if(!root&&!path.value.trim())return notify('请填写文件夹路径')
    await post({action:'connect',path:root?'':path.value.trim()})
    noteClips.clear();await syncPlan();await vaultPanel(run)
  }))
  panel.append(el('p','hint','本机只读检索，每个工作区单独连接。首次搜索会建立临时索引，只向模型发送勾选的摘录。断开连接后历史任务的摘录仍保留。'))
  panel.append(el('p','hint',linked?'已跟随 Obsidian，按保管库 ID 更新路径。':root?'当前为本机路径，未匹配到 Obsidian 登记的库。':'检测到 '+paths.length+' 个本机保管库。'),localButton('重新检测',()=>vaultPanel(run)))
  for(const name of paths.filter(p=>p!==root))panel.append(localButton('连接 '+name,async()=>{
    await post({action:'connect',path:name});noteClips.clear();await syncPlan();await vaultPanel(run)
  }))
  if(!root)return
  if(run){
    const title=el('input'),body=el('textarea','reply')
    title.value=run.goal.slice(0,80).replace(/\s+/g,' ');title.maxLength=100
    body.rows=12;body.value=chosen(run.steps.final)
    panel.append(title,body,localButton('保存为新笔记',async()=>{
      if(!confirm('确认在 '+root+' 的 inbox 目录新建一份 Markdown 草稿？不会覆盖原笔记。'))return
      const {file}=await post({action:'write',confirm:root,title:title.value,text:body.value})
      noteClips.clear();dialog.close();notify('已保存至 '+file)
    },'primary'))
    return
  }
  const bar=el('div','row'),input=el('input'),list=el('div'),selected=el('div','row wrap')
  input.placeholder='搜索标题或正文';input.maxLength=120
  function show(){
    selected.replaceChildren()
    for(const [key,m] of noteClips){
      selected.append(localButton(m.name+' ×',()=>{noteClips.delete(key);show();list.replaceChildren();return syncPlan()},'source'))
    }
  }
  async function search(refresh){
    if(!input.value.trim())return notify('请输入搜索词')
    list.replaceChildren(el('p','hint','正在本地检索…'))
    const result=await post({action:'search',query:input.value,refresh})
    if(!bar.isConnected)return
    if(refresh){noteClips.clear();show();await syncPlan()}
    list.replaceChildren(el('p','hint','索引 '+result.total+' 段 · '+result.results.length+' 条结果'+(result.limited?' · 已到索引上限，部分笔记未收录':'')))
    for(const m of result.results){
      const block=el('div','memcard'),title=el('label','remember'),ck=el('input')
      ck.type='checkbox';ck.checked=noteClips.has(m.id)
      ck.onchange=()=>{
        if(ck.checked&&noteClips.size>=6){ck.checked=false;return notify('最多选 6 段')}
        if(ck.checked)noteClips.set(m.id,m);else noteClips.delete(m.id)
        show();syncPlan()
      }
      title.append(ck,el('b','',m.name))
      block.append(title,el('p','',m.text));list.append(block)
    }
  }
  bar.append(input,localButton('搜索',()=>search(false)),localButton('重建索引',()=>search(true)),button('完成','close','check','primary'))
  input.onkeydown=e=>{if(e.key==='Enter')bar.querySelector('button').click()}
  panel.append(bar,selected,list);show()
}
