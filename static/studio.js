'use strict'
let renderer
function markdown(text){
  if(!window.markdownit)return plainMarkdown(text)
  if(!renderer){
    renderer=window.markdownit({html:false,linkify:false,breaks:true})
    renderer.disable(['image','link','autolink'])
    renderer.inline.ruler.before('escape','formula',(state,silent)=>{
      const found=state.src.slice(state.pos).match(/^(\$\$[\s\S]+?\$\$|\$[^\s$][^$\n]*?\$|\\\([\s\S]+?\\\)|\\\[[\s\S]+?\\\])/)
      if(!found)return false
      if(!silent)state.push('text','',0).content=found[0]
      state.pos+=found[0].length
      return true
    })
  }
  const box=el('article','paper rich')
  box.innerHTML=renderer.render(text)
  for(const code of box.querySelectorAll('pre code')){
    const lang=code.className.replace('language-','')
    if(window.hljs?.getLanguage(lang)&&code.textContent.length<30000)hljs.highlightElement(code)
  }
  if(window.renderMathInElement)renderMathInElement(box,{throwOnError:false,trust:false,maxExpand:200,maxSize:15,
    delimiters:[['$$','$$',true],['\\[','\\]',true],['\\(','\\)',false],['$','$',false]].map(([left,right,display])=>({left,right,display}))})
  for(const table of box.querySelectorAll('table')){
    const wrap=el('div','tablewrap');table.replaceWith(wrap);wrap.append(table)
  }
  return box
}
function toggleInspector(){
  document.body.classList.toggle(matchMedia('(min-width:1200px)').matches?'folded':'peek')
}
function meter(label,value,max,caption,warning=false){
  const root=el('div','meter'+(warning?' alert':'')),row=el('div','row'),bar=el('progress')
  row.append(el('span','',label),el('b','',caption))
  bar.max=max||1;bar.value=value;bar.setAttribute('aria-label',label)
  root.append(row,bar);return root
}
const yuan=v=>'¥'+Number(v).toFixed(4)
function inspector(){
  drawQuotaBars()
  const box=$('#inspector'),r=current,p=r?r.routing:preview?.routing
  const head=el('div','row'),hide=button('','inspector','close','icon')
  hide.title='收起侧栏'
  head.append(el('h2','',r?'协作动态':'分工预览'),el('div','spacer'),hide)
  box.replaceChildren(head)
  const steps=r?.steps||preview?.steps||{}, list=el('div','feed')
  for(const [k,s] of Object.entries(steps)){
    const member=(r?.roles||roles)[s.role],b=button('','step',null,'feeditem')
    b.dataset.key=k
    const id=r?s.provider||member.provider:preview?.plan?.[k],desc=el('div')
    desc.append(el('b','',s.title),el('small','',provider(id)+(r?' · '+(s.verdict||statusText[s.status]):'')))
    if(s.output||s.error)desc.append(el('p','',(s.error||s.output).replace(/[#*]/g,'').slice(0,90)))
    b.append(avatar(s.role),desc);list.append(b)
  }
  if(!list.childElementCount)list.append(el('p','hint',preview?.error||'正在准备分工…'))
  box.append(list)
  if(r?.notice)box.append(el('p','thread-note',r.notice))
  const budget=el('section','costs'),title=el('div','row')
  title.append(el('b','','用量与预算'),el('div','spacer'),button('统计','stats','chart'))
  budget.append(title)
  if(p){
    const n=r?p.attempts.length:Object.keys(steps).length
    budget.append(meter(r?'已调用':'计划调用',n,p.total,n+' / '+p.total+' 次'))
    if(r){
      const records=Object.values(steps).flatMap(s=>[s,...(s.extras||[])])
      const fees=records.filter(s=>s.microCny!=null).reduce((v,s)=>v+s.microCny,0)/1e6
      const hasCost=records.some(s=>s.microCny!=null)
      budget.append(el('small','','基础计划 '+(r.baseCalls||Object.keys(steps).length)+' 步'+(hasCost?' · DS 估算 '+yuan(fees):' · 暂无费用记录')))
    }
  }
  const daily=p?.dayCny??config.settings.dayCny
  budget.append(meter('今日 DS',spent,daily,yuan(spent)+' / ¥'+daily,spent>=daily))
  budget.append(el('small','','含未结算预留 · 全工作区'))
  for(const id of ['codex','agy']){
    const q=quotas[id]
    if(!q?.windows?.length)continue
    const w=q.windows.reduce((a,b)=>a.left<b.left?a:b)
    const low=w.left<config.settings.low
    const entry=meter(provider(id)+' · '+w.label,w.left,100,(low?'偏低 · ':'')+w.left+'%',low)
    if(w.reset)entry.append(el('small','',new Date(w.reset*1000).toLocaleString()+' 重置'))
    budget.append(entry)
  }
  box.append(budget)
  if(space){
    const source=button('','library','file','source')
    source.append(el('span','',r?contextSummary(r):space.name+' · '+picked.size+' 份资料'))
    box.append(source)
  }
}
