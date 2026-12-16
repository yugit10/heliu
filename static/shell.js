'use strict'
function sourceMenu(){
  modal('资料与记忆')
  for(const [action,name,desc,glyph] of [
    ['library','项目资料',space?'选择共享文件或编辑项目背景':'先创建项目，再导入共享文件','file'],
    ['memories','记忆中心','审核、搜索和管理可复用的决定','book'],
    ['vault','Obsidian 笔记','从本机笔记中挑选摘录','search']]){
    const b=button(name,action,glyph,'taskline')
    b.append(el('span','',desc),icon('right'));panel.append(b)
  }
}
function sampleMenu(){
  modal('模板库')
  ;['竞品分析','活动策划','研究方案'].forEach((name,i)=>{
    const b=el('button','taskline')
    b.dataset.template=i
    b.append(el('b','',name),el('span','',templates[i]));panel.append(b)
  })
  panel.append(button('查看离线协作示例','example','book','outline'))
}
function collapseDetails(r,head){
  const root=$('#overview'),d=el('details','summaryDetails')
  d.id='detailsBody'
  const summary=el('summary','',r.goal.slice(0,50)+(r.goal.length>50?'…':'')+' · 任务与调用详情')
  d.append(summary,...Array.from(root.children).filter(x=>x!==head))
  head.querySelector('h2').textContent='交付记录'
  root.append(d)
  if(r.notice||r.acceptance==='待核实')root.append(el('p','thread-note',r.notice||'有待核实项，请检查最终成果。'))
}
