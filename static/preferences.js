'use strict'
const ui={theme:'跟随系统',width:235,mask:false,compact:false,alerts:false,project:''}
const media=matchMedia('(prefers-color-scheme: dark)')
let saveChain=Promise.resolve(),draftTimer
function storeLocal(key,value){
  window.draftsSaved=false
  const snapshot=JSON.parse(JSON.stringify(value))
  saveChain=saveChain.then(()=>api('desktop',{key,value:snapshot})).catch(()=>notify('本机保存失败，请检查磁盘'))
  const pending=saveChain
  pending.then(()=>{if(pending===saveChain)window.draftsSaved=true})
  return saveChain
}
function applyUi(){
  document.documentElement.classList.toggle('dark',ui.theme==='深色'||(ui.theme==='跟随系统'&&media.matches))
  document.documentElement.style.setProperty('--rail',Math.min(360,Math.max(205,Number(ui.width)||235))+'px')
  document.body.classList.toggle('compact',!!ui.compact)
  maskAmounts()
}
function saveUi(){applyUi();return storeLocal('prefs',ui)}
function flushDraft(){
  clearTimeout(draftTimer)
  const {important,economy,size,remember,compactInput,extract,staged}=requestBody()
  return storeLocal('draft:'+scopeId(),{goal:$('#goal').value,accept:$('#accept').value,important,economy,size,remember,compactInput,extract,staged})
}
function scheduleDraft(){
  clearTimeout(draftTimer)
  draftTimer=setTimeout(flushDraft,240)
}
async function restoreUi(){
  const data=await api('desktop')
  Object.assign(ui,data.prefs||{})
  for(const [k,v] of Object.entries(data))if(k.startsWith('draft:'))drafts.set(k.slice(6),v)
  applyUi();media.onchange=applyUi
  const rail=el('div','grip')
  rail.title='拖动调整侧栏，双击恢复'
  $('#sidebar').append(rail)
  rail.onpointerdown=e=>rail.setPointerCapture(e.pointerId)
  rail.onpointermove=e=>{
    if(rail.hasPointerCapture(e.pointerId)){ui.width=Math.min(360,Math.max(205,e.clientX));applyUi()}
  }
  rail.onlostpointercapture=saveUi
  rail.ondblclick=()=>{ui.width=235;saveUi()}
  $('#compose').addEventListener('input',scheduleDraft)
  $('#compose').addEventListener('change',scheduleDraft)
  $('#important').addEventListener('change',scheduleDraft)
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!dialog.open)reading(false)})
}
function appearance(){
  settingsPage('appearance')
  const theme=dropdown(['跟随系统','浅色','深色'],ui.theme,'主题')
  theme.onchange=()=>{ui.theme=theme.value;saveUi()}
  const alerts=el('input'),row=el('label','remember')
  alerts.type='checkbox';alerts.checked=ui.alerts
  alerts.onchange=()=>{ui.alerts=alerts.checked;saveUi()}
  row.append(alerts,document.createTextNode('在后台完成或需要处理时通知我'))
  panel.append(theme,row,el('p','hint','系统通知不包含任务正文。拖动左栏边缘调整宽度。任务目标、验收条件和协作模式自动保存到本机，重新启动后需重选资料与笔记。'),localButton('恢复侧栏',()=>{ui.compact=false;ui.width=235;saveUi()}))
}
function reading(on){
  document.body.classList.toggle('reading',on)
  const b=$('#readMode')
  if(b)b.textContent=on?'退出专注':'专注阅读'
}
function checkAlerts(list){
  if(!ui.alerts)return
  const active=new Set(runs.filter(x=>x.status==='running').map(x=>x.id))
  if(list.some(x=>active.has(x.id)&&x.status!=='running'))window.chrome?.webview?.postMessage('finished')
}
