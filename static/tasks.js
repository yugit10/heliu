'use strict'
const scoped=()=>runs.filter(r=>(r.project||'')===scopeId())
function historyList(){
  const all=scoped(),list=all.filter(x=>!x.archived)
  $('#inboxCount').textContent=list.filter(r=>r.attention).length
  const history=$('#history')
  history.replaceChildren()
  for(const [title,items] of [['置顶',list.filter(r=>r.pinned)],['运行中',list.filter(r=>!r.pinned&&r.status==='running')],['最近',list.filter(r=>!r.pinned&&r.status!=='running')],['已归档',all.filter(r=>r.archived)]]){
    if(!items.length)continue
    const group=el('details'),summary=el('summary','',title+' · '+items.length)
    group.open=title!=='已归档'||!!history.dataset.archive
    if(title==='已归档')group.ontoggle=()=>{if(group.isConnected)history.dataset.archive=group.open?'1':''}
    group.append(summary)
    for(const r of items){
      const b=button('','open',null,'history-item '+(r.id===current?.id?'active':''))
      b.dataset.id=r.id;b.title=r.goal+' · '+statusText[r.status]
      b.append(el('i','dot '+r.status),el('span','',r.goal))
      const line=el('div','taskEntry')
      line.append(b,localButton('···',()=>organize(r),'more'))
      line.lastChild.title='置顶与归档'
      group.append(line)
    }
    history.append(group)
  }
  if(!history.children.length)history.append(el('p','empty','暂无任务记录'))
}
function organize(r){
  modal('管理任务')
  panel.append(el('p','',r.goal))
  for(const [key,name] of [['pinned',r.pinned?'取消置顶':'置顶'],['archived',r.archived?'移出归档':'归档']]){
    if(key==='archived'&&['running','waiting'].includes(r.status))continue
    panel.append(localButton(name,async()=>{
      await api('runs/'+r.id+'/organize',{[key]:!r[key]})
      dialog.close();await refresh()
    }))
  }
}
function palette(){
  modal('全局搜索')
  const q=el('input'),list=el('div')
  q.placeholder='任务、正文、项目、资料、记忆或操作';q.maxLength=100
  panel.append(q,list);q.focus()
  let timer,index=0
  function highlight(){
    Array.from(list.children).forEach((b,i)=>b.classList.toggle('selected',i===index))
    list.children[index]?.scrollIntoView({block:'nearest'})
  }
  function add(name,text,fn){
    const b=localButton('',fn,'taskline')
    b.append(el('b','',name),el('span','',text));list.append(b)
  }
  async function show(){
    const term=q.value.trim()
    list.replaceChildren();index=0
    for(const [id,[name]] of Object.entries({...pages,new:['新建任务'],sources:['资料与记忆'],vault:['Obsidian 笔记'],inbox:['待处理']})){
      if(name.toLowerCase().includes(term.toLowerCase()))add('操作',name,()=>act(button('',id)))
    }
    highlight()
    if(!term)return
    const results=await api('find',{q:term})
    if(!q.isConnected||term!==q.value.trim())return
    for(const r of results){
      const project=projectList.find(p=>p.id===r.project)
      add(({projects:'项目',runs:'任务',memories:'记忆'})[r.type],(project?.name||'个人')+' · '+r.text,async()=>{
        switchSpace(r.project||'')
        if(r.type==='runs'){
          navigate(await api('runs/'+r.id))
          if(r.key)await stepDetail(r.key)
        }else if(r.type==='memories'){
          await memories()
          const input=panel.querySelector('input[placeholder]')
          if(input){input.value=term;input.dispatchEvent(new Event('input'))}
        }else if(r.key){
          modal(project.files[r.key].name);panel.append(el('pre','',project.files[r.key].text))
        }else projectForm(true)
      })
    }
    if(!list.children.length)list.append(el('p','hint','没有找到相关内容'))
    highlight()
  }
  q.oninput=()=>{clearTimeout(timer);list.replaceChildren();timer=setTimeout(()=>show().catch(e=>notify(e.message)),180)}
  q.onkeydown=e=>{
    if(e.key==='Enter'){e.preventDefault();list.children[index]?.click()}
    if(['ArrowUp','ArrowDown'].includes(e.key)&&list.children.length){
      e.preventDefault();index=(index+(e.key==='ArrowUp'?-1:1)+list.children.length)%list.children.length;highlight()
    }
  }
  show()
}
