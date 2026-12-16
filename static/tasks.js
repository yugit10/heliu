'use strict'
const scoped=()=>runs.filter(r=>(r.project||'')===scopeId())
function historyList(){
  const all=scoped(),list=all.filter(x=>!x.archived)
  $('#inboxCount').textContent=list.filter(r=>r.attention).length
  const history=$('#history')
  const stamp=JSON.stringify([current?.id,scopeId(),all])
  if(historyList.last===stamp)return
  historyList.last=stamp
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
let refreshBoard=()=>{}
function taskBoard(){
  modal('任务看板')
  dialog.classList.add('wide')
  const selected=new Set(),list=el('div'),split=el('div','splitView'),bar=el('div','row')
  let token=0,last=''
  panel.append(bar,list,split)
  const compare=localButton('分屏对照',async()=>{list.hidden=true;split.hidden=false;last='';await refreshBoard()},'primary')
  const back=localButton('返回列表',()=>{split.hidden=true;list.hidden=false;split.replaceChildren();last='';refreshBoard()})
  bar.append(button('新建任务','new','plus','outline'),el('div','spacer'),back,compare)
  split.hidden=true
  function updateButtons(){
    compare.hidden=list.hidden;back.hidden=!list.hidden
    compare.disabled=selected.size!==2
    compare.textContent='分屏对照 '+selected.size+' / 2'
  }
  async function draw(){
    if(!bar.isConnected||!dialog.open){refreshBoard=()=>{};return}
    updateButtons()
    const all=scoped().filter(t=>!t.archived)
    const stamp=all.map(t=>t.id+t.status).join()
    if(!list.hidden){
      if(last===stamp&&list.children.length)return
      last=stamp;list.replaceChildren()
      for(const [name,group] of [['进行中',['running']],['待处理',['waiting','failed','stopped']],['已完成',['done']]]){
        const items=all.filter(x=>group.includes(x.status))
        if(!items.length)continue
        list.append(el('h3','',name+' · '+items.length))
        for(const item of items){
          const line=el('div','row'),pick=el('input'),open=button('','open',null,'taskline')
          open.dataset.id=item.id
          open.append(badge(item.status),el('span','',item.goal),icon('right'))
          pick.type='checkbox';pick.checked=selected.has(item.id);pick.setAttribute('aria-label','对照 '+item.goal)
          pick.onchange=()=>{
            if(pick.checked&&selected.size===2){pick.checked=false;return notify('最多同时对照两个任务')}
            if(pick.checked)selected.add(item.id);else selected.delete(item.id)
            updateButtons()
          }
          line.append(pick,open);list.append(line)
        }
      }
      if(!all.length)list.append(el('p','hint','这里会显示当前工作区的任务。'))
      return
    }
    const n=++token
    if(last===stamp&&!all.some(x=>selected.has(x.id)&&x.status==='running'))return
    const tasks=await Promise.all([...selected].map(id=>api('runs/'+id)))
    if(n!==token||!dialog.open||!bar.isConnected||split.hidden)return
    last=stamp
    for(const [i,r] of tasks.entries()){
      const sig=Object.values(r.steps).map(s=>s.status).join()+r.status
      if(split.children[i]?.dataset.sig===sig)continue
      const box=el('section'),open=localButton('打开任务',()=>navigate(r))
      box.dataset.sig=sig
      const top=el('div','row')
      top.append(badge(r.status),el('div','spacer'),open)
      box.append(top,el('h3','',r.goal),el('p','hint',r.checkpoint||''))
      for(const s of Object.values(r.steps))box.append(el('p','hint',s.title+' · '+shortModel(s.provider||r.roles[s.role].provider)+' · '+statusText[s.status]))
      if(r.steps.final.output)box.append(markdown(chosen(r.steps.final)))
      if(split.children[i])split.children[i].replaceWith(box);else split.append(box)
    }
  }
  refreshBoard=()=>draw().catch(e=>notify(e.message))
  refreshBoard()
}
