const nav = document.querySelector('nav')
const content = document.querySelector('#content')
const notice = document.querySelector('#status')
const {decision,review,progress,respond,clearDraft,hasOverride} = createViews(submit)
let pages = [], busy = false, refresh
async function save(payload,label) {
  if (busy) return false
  busy = inspector.inert = content.inert = true
  refresh?.abort()
  refresh = null
  notice.classList.remove('error')
  notice.textContent = 'Saving · '+label
  try {
    const response = await fetch('/reply', {method:'POST', headers:{'Content-Type':'application/json'},
      signal:AbortSignal.timeout(45000),body:JSON.stringify(payload)})
    if (!response.ok) {
      notice.classList.add('error')
      notice.textContent = (response.status===409?'Item changed. Nothing saved. Refresh and review again.':'Could not save. Try again.')+' · '+label
      return false
    }
    return true
  } catch {
    notice.classList.add('error')
    notice.textContent = 'Save unconfirmed. Refresh to check · '+label
    return false
  } finally {
    busy = inspector.inert = content.inert = false
  }
}

function acknowledge(message) {
  notice.textContent = message
  setTimeout(()=>{ if (notice.textContent===message) notice.textContent='' },4500)
  load()
}

async function submit(p, action, items, text = '') {
  const route = location.hash
  const [item] = items
  const label = item.question || item.title
  if (!await save({name:p.name,action,keys:items.map(i=>i.key),text},label)) return
  const stayed = location.hash===route
  if (action==='seen') {
    for (const work of items) work.seen = true
  } else {
    clearDraft(p,item)
    if (!item.replies?.some(r=>r.action===action && r.text===text))
      item.replies = [...item.replies || [],{action,text,sent:false}]
  }
  if (action==='answer' && stayed) {
    const project = pages.find(p=>p.name===new URLSearchParams(route.split('?')[1]).get('project'))
    const next = queues(project?[project]:pages).Inbox.find(x=>queueName(x)==='open')
    navigate(next?messageURL(next.id,project):inboxRoute()+suffix(project),true)
  } else draw()
  const message = (action==='seen'?'Marked reviewed · ':'Saved · ')+label
  acknowledge(stayed?message:'')
}
function queues(programs) {
  const lists = {Inbox:[],Review:[],Progress:[]}
  for (const p of programs) {
    for (const d of p.decisions) if (inboxRoute()!=='#confirm' || d.escalation) lists.Inbox.push({p,id:p.name+'/'+(d.id || d.key),
      d,render:box=>decision(box,p,d)})
    const groups = new Map()
    for (const w of p.work.filter(w=>complete(w) && !w.seen)) {
      const name = w.repo || p.title
      if (!groups.has(name)) groups.set(name,[])
      groups.get(name).push(w)
    }
    for (const [name,items] of groups) {
      const title = name+' · '+items.length+(items.length===1?' change':' changes')
      lists.Review.push({p,id:p.name+'/'+name,title,items,render:box=>review(box,p,{title,items})})
    }
    lists.Progress.push(p)
  }
  return lists
}
const stamp = document.querySelector('#stamp')
const tools = document.querySelector('#tools')
const localLater = new Map()
let selected, search = '', author = 'All'
const laterPrefix = 'coordinator-later/'
function isLater(entry) {
  const key = laterKey(entry)
  if (localLater.has(key)) return localLater.get(key)
  try { return localStorage.getItem(key)==='1' }
  catch { return false }
}

function toggleLater(entry,project) {
  const key = laterKey(entry)
  const save = !isLater(entry)
  try {
    if (save) localStorage.setItem(key,'1')
    else localStorage.removeItem(key)
    localLater.delete(key)
  } catch {
    localLater.set(key,save)
  }
  navigate(inboxRoute()+suffix(project),true)
  if (localLater.has(key)) notice.textContent = 'Later is available only until you reload this page.'
}
window.addEventListener('storage',event=>{
  if (event.key && !event.key.startsWith(laterPrefix)) return
  if (event.key) localLater.delete(event.key)
  else localLater.clear()
  if (refreshPager) refreshPager()
  else if (content.querySelector('.hero') && !document.querySelector('dialog[open]')) draw()
})
const scope = document.querySelector('#scope')
const suffix = p => p?'?project='+encodeURIComponent(p.name):''
const inboxRoute = ()=>/^#confirm(?:[/?]|$)/.test(location.hash)?'#confirm':'#inbox'
const messageURL = (id,p) => inboxRoute()+'/'+encodeURIComponent(id)+suffix(p)

function scopeHeading(project,route) {
  const choose = p=>navigate(route+suffix(p))
  const name = project?.title || 'All projects'
  if (pages.length && (!project || pages.length>1)) {
    const change = button(scope,name,()=>{
      const dialog = document.querySelector('#picker')
      dialog.replaceChildren()
      const row = el(dialog,'div',null,'row')
      el(row,'h3','Jump to')
      control(row,'Close','close',()=>dialog.close())
      const search = el(dialog,'input')
      search.type = 'search'
      search.placeholder = 'Find a project'
      search.setAttribute('aria-label',search.placeholder)
      const results = el(dialog,'div')
      search.oninput = ()=>{
        results.replaceChildren()
        for (const item of [null,...pages]) {
          const label = item?.title || 'All projects'
          if (!label.toLowerCase().includes(search.value.trim().toLowerCase())) continue
          const pick = button(results,label,()=>choose(item))
          if (item===project) icon(pick,'check')
        }
        if (!results.childElementCount) el(results,'p','No matches')
      }
      search.oninput()
      dialog.showModal()
      search.focus()
    })
    change.setAttribute('aria-label','Switch from '+name)
    icon(change,'down')
  } else scope.textContent = name
}

function navigate(url,replace=false) {
  if (replace) history.replaceState(null,'',url)
  else history.pushState(null,'',url)
  visit()
}
function visit() {
  document.querySelectorAll('dialog[open]').forEach(d=>d.close())
  if (!busy) notice.textContent = ''
  draw()
  const target = content.querySelector('input[type=search], .message[aria-current]') || content.querySelector('h2')
  if (target?.tagName==='H2') target.tabIndex = -1
  target?.focus({preventScroll:true})
  window.scrollTo(0,0)
  if (target?.matches('.message')) target.scrollIntoView({block:'nearest'})
}
window.addEventListener('popstate',visit)

function inbox(parent,list,project) {
  const messages = el(parent,'div',null,'messages')
  for (const {id,p,d} of list) {
    const a = messageRow(messages,p,d,messageURL(id,project))
    a.dataset.focus = id
    a.onclick = event => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
      event.preventDefault()
      navigate(a.hash)
    }
    if (id===selected) a.setAttribute('aria-current','true')
  }
}
function backToInbox(project) {
  const back = button(nav,'',()=>navigate(inboxRoute()+suffix(project),true))
  back.className = 'back'
  icon(back,'left')
  back.append('Inbox')
}
let refreshPager
function pageThrough(entries,entry,project,isReview) {
  if (!isReview) selected = entry.id
  document.title = (entry.title || entry.d.question)+' · Coordinator'
  if (!isReview && queueName(entry)==='open') offerRecommendations(entries,project)
  const article = el(content,'article',null,isReview?'review':'letter')
  entry.render(article)
  const toggle = !isReview && !answerFor(entry.d) && button(article.querySelector('.actions'),'',()=>toggleLater(entry,project))
  if (toggle) toggle.className = 'later'
  function update() {
    nav.querySelector('.steps')?.remove()
    const queue = isReview ? null : queueName(entry)
    if (toggle) toggle.textContent = queue==='later'?'Bring back':'Later'
    const list = isReview ? entries : entries.filter(x=>queueName(x)===queue)
    if (list.length<2) return
    const index = list.indexOf(entry)
    const url = i=>isReview?'#review/'+encodeURIComponent(list[i].id)+suffix(project):messageURL(list[i].id,project)
    const steps = el(nav,'div',null,'steps')
    control(steps,'Previous','left',()=>navigate(url(index-1),true)).disabled = index===0
    el(steps,'span',(index+1)+' / '+list.length)
    control(steps,'Next','right',()=>navigate(url(index+1),true)).disabled = index===list.length-1
  }
  update()
  if (toggle) refreshPager = update
}

function showBatches(parent,batches,project) {
  for (const {id,p,items,title} of batches) {
    const open = button(parent,'',()=>navigate('#review/'+encodeURIComponent(id)+suffix(project)))
    open.className = 'batch'
    const body = el(open,'span')
    el(body,'small',p.title)
    el(body,'b',items.length===1?items[0].title:title)
    if (items.length>1) el(body,'span',items.map(w=>w.title).join(' · '),'summary')
    const photo = items.flatMap(w=>w.media || []).find(m=>!recording(m.file))
    if (photo) {
      const image = el(open,'img')
      image.src = '/media/'+photo.file
      image.alt = photo.caption || ''
    }
    icon(open,'right')
  }
}
function showProject(parent,p) {
  projectRow(parent,p,()=>navigate('#progress'+suffix(p)))
}
const laterKey = ({p,d})=>laterPrefix+p.name+'/'+d.key
function queueName(entry) {
  const answer = answerFor(entry.d)
  if (answer) return answer.sent && entry.d.escalation?'confirm':'sent'
  return isLater(entry)?'later':'open'
}
function canAccept(entry) {
  const {p,d} = entry
  return Number.isInteger(d.batchChoice) && !d.replies?.length && !isLater(entry) && !hasOverride(p,d)
}

function offerRecommendations(entries,project) {
  if (!entries.some(canAccept)) return
  const open = button(content,'Accept all recommendations',()=>{
    const eligible = entries.filter(canAccept)
    if (!eligible.length) {
      notice.textContent = 'No reversible recommendations left without a draft or another choice.'
      return
    }
    showRecommendations(eligible,project)
  })
  open.className = 'accept-all'
  open.setAttribute('aria-haspopup','dialog')
  icon(open,'right')
}

const excluded = new Set()
function showRecommendations(entries,project) {
  const dialog = document.querySelector('#recommendations')
  dialog.replaceChildren()
  dialog.onclose = ()=>{ if (!dialog.open) dialog.replaceChildren() }
  const header = el(dialog,'div',null,'row')
  el(header,'h3','Accept recommendations?').id = 'recommendation-title'
  control(header,'Close','close',()=>dialog.close())
  el(dialog,'p','Only reversible quick picks are included. Uncheck any you want to review separately.','summary')
  const list = el(dialog,'div')
  const checks = entries.map(entry=>{
    const {p,d} = entry
    const option = d.options[d.batchChoice]
    const pick = el(list,'div',null,'pick')
    const row = el(pick,'label')
    const check = el(row,'input')
    check.type = 'checkbox'
    const key = laterKey(entry)
    check.checked = !excluded.has(key)
    check.onchange = ()=>check.checked?excluded.delete(key):excluded.add(key)
    const body = el(row,'span')
    el(body,'small',p.title)
    el(body,'b',d.question)
    el(body,'strong',option.label)
    el(body,'span',option.effect)
    const attached = d.options.map(o=>optionMedia(d,o))
    evidence(pick,{media:d.media?.filter(m=>m===attached[d.batchChoice] || !attached.includes(m))})
    return check
  })
  const actions = el(dialog,'div',null,'row')
  button(actions,'Cancel',()=>dialog.close()).className = 'cancel'
  const selected = ()=>entries.filter((_,i)=>checks[i].checked)
  const accept = button(actions,'',async()=>{
    const batch = selected()
    dialog.close()
    if (!batch.length || !batch.every(canAccept)) {
      draw()
      notice.textContent = 'Selection changed. Nothing saved. Review again.'
      return
    }
    const route = location.hash
    const picks = batch.map(({p,d})=>[p.name,d.key])
    const label = batch.length===1?'1 recommendation':batch.length+' recommendations'
    if (!await save({action:'accept-recommendations',picks},label)) return
    for (const {p,d} of batch) {
      clearDraft(p,d)
      d.replies = [{action:'answer',text:d.options[d.batchChoice].label,sent:false}]
    }
    if (location.hash===route) navigate(inboxRoute()+suffix(project),true)
    else draw()
    acknowledge('Saved · '+label)
  },true)
  list.onchange = ()=>{
    const count = selected().length
    accept.disabled = !count
    accept.textContent = 'Accept '+count
  }
  list.onchange()
  dialog.showModal()
}

function home(lists,project) {
  const missed = lists.Progress.flatMap(p=>(p.undelivered || []).map(r=>({p,r})))
  if (missed.length) {
    const panel = el(content,'details',null,'reply')
    el(panel,'summary','Not delivered · '+missed.length)
    for (const {p,r} of missed) {
      el(panel,'small',p.title+' · '+r.item+' changed')
      el(panel,'p',r.text)
    }
  }
  const groups = {open:[],later:[],confirm:[],sent:[]}
  for (const entry of lists.Inbox) groups[queueName(entry)].push(entry)
  const {open,later:saved,confirm:confirmations,sent} = groups
  const head = el(content,'div',null,'row hero')
  el(head,'h2',open.length?'Needs you':confirmations.length?'Confirm in T3':sent.length?'Waiting for T3':
    saved.length?'No new decisions':'No decisions waiting')
  if (open.length) {
    const start = button(head,'Review '+open.length,()=>navigate(messageURL(open[0].id,project)),true)
    icon(start,'arrow')
    offerRecommendations(open,project)
    inbox(content,open,project)
  }
  if (confirmations.length) {
    if (open.length) el(content,'h2','Confirm in T3','group')
    el(content,'p','Your answers reached T3. These actions are still on hold.','summary')
    inbox(content,confirmations,project)
  }
  if (saved.length) {
    const panel = el(content,'details',null,'saved')
    el(panel,'summary','Later · '+saved.length)
    inbox(panel,saved,project)
  }
  if (sent.length) {
    if (open.length || confirmations.length) el(content,'h2','Waiting for T3','group')
    inbox(content,sent,project)
  }
  const projects = lists.Progress.filter(p=>p.work.some(w=>w.state!=='scrapped'))
  const other = lists.Progress.filter(p=>!projects.includes(p))
  if (projects.length) {
    el(content,'h2','Project progress','group')
    for (const p of projects) showProject(content,p)
  }
  if (lists.Review.length) {
    const head = el(content,'div',null,'row group')
    el(head,'h2','Recently finished')
    el(head,'small','Optional review')
    showBatches(content,lists.Review,project)
  }
  if (other.length) {
    const panel = el(content,'details',null,'saved')
    el(panel,'summary','Other projects · '+other.length)
    for (const p of other) showProject(panel,p)
  }
  button(content,'Decision history',()=>openBrowse('history',project)).className='history-link'
}

function openBrowse(route,project) {
  search = ''
  author = 'All'
  navigate('#'+route+suffix(project))
}
function historyRow(parent,p,d) {
  const row = el(parent,'div',null,'receipt')
  const who = d.status==='answered'?'You':'Coordinator'
  el(row,'small',[p.title,who,d.applied?'Applied':'Awaiting application'].join(' · '))
  el(row,'h3',d.question)
  el(row,'p',d.answer)
  el(row,'small','Asked '+decisionTime(d.date).toLocaleDateString())
  if (!d.reopen) return
  const copy = button(row,'Copy to reopen in T3',async()=>{
    try {
      await navigator.clipboard.writeText(d.reopen)
      copy.textContent = 'Copied · paste in T3'
    } catch {
      const field = el(row,'textarea')
      field.readOnly = true
      field.value = d.reopen
      field.setAttribute('aria-label','Copy this request into T3')
      field.select()
      copy.remove()
    }
  })
}
function browse(lists,project,historyOnly) {
  el(content,'h2',historyOnly?'Decision history':'Search')
  const input = el(content,'input')
  input.type = 'search'
  input.placeholder = historyOnly?'Find a decision or answer':'Find a project, decision or update'
  input.setAttribute('aria-label',input.placeholder)
  input.value = search
  const filters = el(content,'div',null,'filters')
  const matches = el(content,'div')
  function show() {
    matches.replaceChildren()
    const has = (...terms)=>terms.join(' ').toLowerCase().includes(search.trim().toLowerCase())
    if (!historyOnly) {
      const asks = lists.Inbox.filter(({p,d})=>has(p.title,d.question,d.context,d.recommendation))
      if (asks.length) inbox(matches,asks,project)
      for (const p of lists.Progress) {
        if (has(p.title,p.goal,p.next,...p.work.flatMap(w=>[w.title,w.blocked]))) showProject(matches,p)
      }
      showBatches(matches,lists.Review.filter(({p,title,items})=>has(p.title,title,...items.map(w=>w.title))),project)
    }
    const records = lists.Progress.flatMap(p=>(p.history || []).map(d=>({p,d})))
    records.sort((a,b)=>decisionTime(b.d.date)-decisionTime(a.d.date))
    for (const {p,d} of records) {
      if (historyOnly && author!=='All' && (author==='You')!==(d.status==='answered')) continue
      if (has(p.title,d.question,d.answer)) historyRow(matches,p,d)
    }
    if (!matches.childElementCount) el(matches,'p',search?'No matches':'No decisions yet','summary')
  }
  if (historyOnly) {
    for (const label of ['All','You','Coordinator']) {
      const pick = button(filters,label,()=>{
        author = label
        for (const b of filters.children) b.setAttribute('aria-pressed',b===pick)
        show()
      })
      pick.setAttribute('aria-pressed',label===author)
    }
  }
  input.oninput = ()=>{search=input.value;show()}
  show()
}

function gates(parent,p,w) {
  for (const d of p.decisions) {
    const block = d.blocks?.find(b=>b.id===w.id)
    if (block) {
      const link = el(parent,'a',block.phase+' · '+d.question,'gate')
      link.href = messageURL(p.name+'/'+(d.id || d.key),p)
    }
  }
}

const activityLog = []
const usd = new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:4})
function elapsed(ms) {
  const seconds = Math.floor(ms/1000)
  if (seconds<60) return seconds+'s'
  if (seconds<3600) return Math.floor(seconds/60)+'m '+seconds%60+'s'
  return Math.floor(seconds/3600)+'h '+Math.floor(seconds/60)%60+'m'
}

const agentKey = a=>a?.alias || a?.agent
function recordActivity(before,after) {
  const names = new Set(after.map(p=>p.name))
  for (let i=activityLog.length-1;i>=0;i--) if (!names.has(activityLog[i].name)) activityLog.splice(i,1)
  for (const p of after) {
    const previous = before.find(x=>x.name===p.name)
    for (const w of p.work) {
      const prior = previous?.work.find(x=>x.id===w.id)
      const a = w.activity
      if (!prior && (!a?.state || complete(w) || w.state==='scrapped')) continue
      const facts = row=>[row.state,row.blocked,agentKey(row.activity),row.activity?.state,row.activity?.approvals,row.activity?.updatedAt,
        row.activity?.model,row.activity?.durationMs,row.activity?.costUsd,row.activity?.stale]
      if (prior && JSON.stringify(facts(prior))===JSON.stringify(facts(w))) continue
      const label = a?.state && !complete(w)?a.state:w.state
      activityLog.push({agent:agentKey(a),usage:a && {...a},name:p.name,title:p.title,work:w.title,label,at:Date.parse(a?.at || a?.updatedAt) || p.synced*1000 || Date.now()})
    }
  }
  activityLog.sort((a,b)=>a.at-b.at)
  if (activityLog.length>200) activityLog.splice(0,activityLog.length-200)
}

function activityFeed(Progress) {
  if (!desktop.matches) return
  inspector.replaceChildren()
  el(inspector,'h2','Activity')
  el(inspector,'small','Latest observations this session')
  const log = el(inspector,'div',null,'observations')
  const names = new Set(Progress.map(p=>p.name))
  for (const event of activityLog.slice().reverse().filter(e=>names.has(e.name) && (!selectedAgent || JSON.stringify([e.name,e.agent])===selectedAgent)).slice(0,40)) {
    const item = el(log,'div',null,'briefing')
    const owner = Progress.find(p=>p.name===event.name).work.find(w=>agentKey(w.activity)===event.agent)
    const agent = owner?.activity?.agent || 'Previous agent'
    el(item,'strong',event.agent?agent+' · '+event.label:event.label)
    if (event.usage) usage(item,event.usage,true)
    el(item,'span',event.work)
    el(item,'small',event.title+' · '+new Date(event.at).toLocaleString())
  }
  if (!log.childElementCount) el(log,'p','No observations yet.','context')
}

function usage(card,a,history=false) {
  const parts = []
  if (a.model) parts.push(a.model)
  if (Number.isFinite(a.durationMs)) parts.push(elapsed(a.durationMs))
  else if (!history && Date.parse(a.createdAt)<=Date.now()) {
    const age = el(card,'small','Thread age '+elapsed(Date.now()-Date.parse(a.createdAt)))
    age.dataset.created = a.createdAt
  }
  if (a.stale) parts.push('Last known · refresh unavailable')
  if (history && a.approvals) parts.push('Pending approvals · '+a.approvals)
  if (Number.isFinite(a.costUsd)) parts.push(usd.format(a.costUsd))
  if (parts.length) el(card,'p',parts.join(' · '),'meta')
}

let selectedAgent = ''
function workView({Progress}) {
  el(content,'h2','Work')
  let rows = Progress.flatMap(p=>p.work.filter(w=>w.state!=='scrapped').map(w=>({p,w})))
  const channel = ({p,w})=>JSON.stringify([p.name,agentKey(w.activity)])
  const agents = new Map(rows.filter(({w})=>w.activity?.agent).map(row=>[channel(row),row]))
  if (!agents.has(selectedAgent)) selectedAgent = ''
  if (agents.size) {
    const picker = el(content,'select',null,'agent-picker')
    picker.setAttribute('aria-label','Filter work by agent')
    el(picker,'option','All agents').value = ''
    for (const [key,{p,w}] of agents) el(picker,'option',p.title+' · '+w.activity.agent).value = key
    picker.value = selectedAgent
    picker.onchange = ()=>{
      selectedAgent = picker.value
      draw()
      content.querySelector('.agent-picker')?.focus()
    }
    if (selectedAgent) rows = rows.filter(row=>channel(row)===selectedAgent)
  }
  activityFeed(Progress)
  if (!rows.length) return el(content,'p','No work recorded yet.','context')
  const observed = w=>Date.parse(w.activity?.at) || 0
  rows.sort((a,b)=>observed(b.w)-observed(a.w))
  for (const [title,roles] of [['Needs attention',['decision','blocked']],['In progress',['active']],['Previews',['shared']],
      ['Waiting',['waiting']],['Completed',['finished']]]) {
    const group = rows.filter(({w})=>roles.includes(workRole(w)))
    if (!group.length) continue
    el(content,'p',title+' · '+group.length,'eyebrow')
    for (const {p,w} of group) {
      const card = el(content,'section',null,'outcome')
      card.dataset.focus = JSON.stringify([p.name,w.id])
      const head = el(card,'div',null,'row')
      el(head,'a',p.title).href = '#progress'+suffix(p)
      state(head,workRole(w),w.state)
      el(card,'h3',w.title)
      const a = w.activity
      if (a && !complete(w)) {
        usage(card,a)
        const line = el(card,'p',a.agent+' · '+(a.state || 'unobserved'),'meta')
        if (observed(w)) {
          const time = el(line,'time',' · '+new Date(a.at).toLocaleString())
          time.dateTime = a.at
          time.dataset.observation = JSON.stringify([p.name,w.id])
        }
        if (a.approvals) el(card,'p','Pending approvals · '+a.approvals,'reply')
      }
      if (w.blocked) el(card,'p',w.blocked,'reply')
      if (w.blockedBy?.length) el(card,'p','Waiting on '+w.blockedBy.map(id=>p.work.find(x=>x.id===id)?.title || id).join(', '))
      gates(card,p,w)
      more(card,w,[w.description])
    }
  }
}

function reviewsView(rows) {
  el(content,'h2','Reviews')
  const pending = rows.filter(({w})=>!complete(w))
  const finished = rows.filter(({w})=>complete(w))
  if (!pending.length && !finished.length) el(content,'p','No changes waiting for review.','context')
  for (const [label,group] of [['Ready to inspect',pending],['Recently finished',finished]]) {
    if (!group.length) continue
    el(content,'p',label+' · '+group.length,'eyebrow')
    for (const {p,w} of group) {
      const card = el(content,'section',null,'outcome')
      reviewDetails(card,p,w,false)
      reviewActions(card,p,w)
    }
  }
}

function topologyView({Progress}) {
  el(content,'h2','Topology')
  for (const p of Progress) {
    const work = p.work.filter(w=>w.state!=='scrapped')
    if (!work.length) continue
    const byId = new Map(work.map(w=>[w.id,w]))
    const nodes = new Map()
    const layers = new Map()
    const agents = new Map()
    for (const w of work) {
      for (const layer of w.layers || []) layers.set(layer.id,w)
      const agent = w.activity?.agent
      if (agent) {
        if (!agents.has(agent)) agents.set(agent,[])
        agents.get(agent).push(w)
      }
    }
    const diagram = el(content,'section',null,'diagram')
    el(diagram,'p',p.title+' · '+work.length+(work.length===1?' outcome':' outcomes')+' · '+agents.size+(agents.size===1?' agent':' agents'),'eyebrow')
    function connect(parent,label,target) {
      if (!target) return el(parent,'small',label)
      const jump = button(parent,label,()=>{
        const node = nodes.get(target)
        node.focus({preventScroll:true})
        node.scrollIntoView({block:'center'})
      })
      jump.className = 'relation'
    }
    for (const w of work) {
      const node = el(diagram,'section',null,'outcome node')
      nodes.set(w,node)
      node.tabIndex = -1
      const agent = w.activity?.agent
      const head = el(node,'div',null,'row')
      el(head,'small',[w.id,agent].filter(Boolean).join(' · '))
      state(head,workRole(w),w.state)
      el(node,'h3',w.title)
      for (const [label,ids] of [['Waiting on ',w.blockedBy],['Provisional on ',w.provisionalOn]]) {
        for (const id of ids || []) {
          const dep = byId.get(id)
          connect(node,label+(dep?.title || id),dep)
        }
      }
      if (w.blocked) el(node,'p',w.blocked,'reply')
      gates(node,p,w)
      for (const layer of w.layers || []) {
        const branch = el(node,'div',null,'branch')
        el(branch,'b',layer.id+' · '+layer.status)
        if (layer.head) el(branch,'code',layer.head.slice(0,8))
        if (layer.stackedOn) {
          const base = layers.get(layer.stackedOn)
          connect(branch,'Stacked on '+layer.stackedOn+(base && base!==w?' · '+base.title:''),base===w?null:base)
        }
        changeLink(branch,layer)
      }
      const peers = agents.get(agent) || []
      if (peers.length>1) {
        const panel = el(node,'details')
        el(panel,'summary','Also with '+agent+' · '+(peers.length-1))
        for (const peer of peers) if (peer!==w) connect(panel,peer.title,peer)
      }
    }
  }
  if (!content.querySelector('.diagram')) el(content,'p','No work recorded yet.','context')
}


function reviewRows({Progress}) {
  const rows = Progress.flatMap(p=>p.work.map(w=>({p,w})))
  return rows.filter(({w})=>['shown','in-review','ready'].includes(w.state))
    .concat(rows.filter(({w})=>complete(w) && !w.seen))
}

let reviewSelection, reviewFocus = false

function stepReview(delta) {
  const label = delta<0?'Previous change':'Next change'
  const target = content.querySelector('.review-steps [aria-label="'+label+'"]')
  if (!target || target.disabled || busy) return false
  target.click()
  return true
}

function reviewSwipe(sheet) {
  let start
  sheet.addEventListener('touchstart',event=>{
    start = event.touches.length===1 && !event.target.closest('a,button,input,textarea,details,pre,video')?
      event.touches[0]:null
  },{passive:true})
  sheet.addEventListener('touchend',event=>{
    if (!start || event.touches.length || !event.changedTouches.length) return
    const end = event.changedTouches[0]
    const dx = end.clientX-start.clientX
    const dy = end.clientY-start.clientY
    start = null
    if (Math.abs(dx)>64 && Math.abs(dx)>2*Math.abs(dy)) stepReview(dx<0?1:-1)
  },{passive:true})
}

function reviewWorkspace(lists,project) {
  const wide = desktop.matches
  const rows = reviewRows(lists)
  const identity = ({p,w})=>JSON.stringify([p.name,w.id || w.key])
  const index = Math.max(0,rows.findIndex(row=>identity(row)===reviewSelection))
  function select(i) {
    if (busy || !rows[i]) return
    reviewSelection = identity(rows[i])
    draw()
    content.querySelector('.review-sheet h3')?.focus()
  }
  function focusToggle(parent) {
    const toggle = button(parent,reviewFocus?'Show list':'One at a time',()=>{
      reviewFocus = !reviewFocus
      draw()
      content.querySelector('.review-focus')?.focus()
    })
    toggle.className = 'review-focus'
    return toggle
  }
  if (!rows.length || (!wide && (!reviewFocus || rows.length===1))) {
    reviewsView(rows)
    if (!wide && rows.length>1) content.querySelector('h2').after(focusToggle(content))
    return
  }
  const {p,w} = rows[index]
  reviewSelection = identity(rows[index])
  const bar = el(content,'div',null,'review-bar')
  el(bar,'h2','Reviews')
  if (!wide) focusToggle(bar)
  const steps = el(bar,'div',null,'review-steps')
  control(steps,'Previous change','left',()=>select(index-1)).disabled = index===0
  el(steps,'span',(index+1)+' / '+rows.length)
  control(steps,'Next change','right',()=>select(index+1)).disabled = index===rows.length-1

  const sheet = el(content,'div',null,'review-sheet')
  sheet.dataset.version = JSON.stringify([p.name,w.id,w.key])
  reviewDetails(sheet,p,w,true)
  if (!wide) reviewSwipe(sheet)

  const target = wide?inspector:content
  if (wide) {
    target.replaceChildren()
    const queue = el(target,'div',null,'review-queue')
    queue.setAttribute('role','group')
    queue.setAttribute('aria-label','Review queue')
    rows.forEach(({p,w},i)=>{
      const pick = button(queue,'',()=>select(i))
      pick.dataset.focus = 'queue'+identity({p,w})
      el(pick,'small',p.title+' · '+w.state)
      el(pick,'b',w.title)
      if (i===index) pick.setAttribute('aria-current','true')
    })
    const current = queue.querySelector('[aria-current]')
    requestAnimationFrame(()=>{
      if (current.isConnected) queue.scrollTop = current.offsetTop-(queue.clientHeight-current.offsetHeight)/2
    })
  }
  const actions = el(target,'div',null,'review-actions')
  reviewActions(actions,p,w)
}

function reviewDetails(sheet,p,w,inline) {
  el(sheet,'small',[p.title,w.repo,w.state].filter(Boolean).join(' · '))
  const title = el(sheet,'h3',w.title)
  if (inline) {
    title.tabIndex = -1
    title.dataset.focus = reviewSelection
    title.setAttribute('aria-live','polite')
  }
  if (w.description) el(sheet,'p',w.description,'context')
  if (w.blocked || w.blockedBy?.length) el(sheet,'p',w.blocked || 'Waiting on '+w.blockedBy.join(', '),'reply')
  const before = sheet.childElementCount
  evidence(sheet,w,inline)
  more(sheet,w,[],true)
  if (before===sheet.childElementCount) el(sheet,'p','No evidence attached yet.','meta')
}

function reviewActions(actions,p,w) {
  gates(actions,p,w)
  respond(actions,p,w,false)
  if (complete(w)) {
    const mark = button(actions,'Mark reviewed',()=>submit(p,'seen',[w]),true)
    mark.classList.add('review-mark')
    el(actions,'small','Dismiss this version only. No merge or approval.')
  }
}


function graphView({Progress},project) {
  const inspector = document.querySelector('#inspector')
  inspector.replaceChildren()
  const nodes = [], edges = []
  let width = 0, height = 0
  const cardWidth = 192, cardHeight = 108, stride = 252, pitch = 148
  for (const p of Progress) {
    const group = p.work.filter(w=>w.state!=='scrapped').map(w=>({
      p,w,key:JSON.stringify([p.name,w.id]),col:0,pending:0,next:[],links:[]
    }))
    if (!group.length) continue
    const ids = new Map(group.map(n=>[n.w.id,n]))
    const layers = new Map()
    for (const n of group) for (const layer of n.w.layers || []) layers.set(layer.id,n)
    for (const to of group) {
      function link(from,kind,label) {
        to.links.push({from,label})
        if (!from || from===to) return
        edges.push({from,to,kind})
        from.next.push(to)
        to.pending++
      }
      for (const id of to.w.blockedBy || []) link(ids.get(id),'wait','Waiting on '+(ids.get(id)?.w.title || id))
      for (const id of to.w.provisionalOn || []) link(ids.get(id),'trial','Provisional on '+(ids.get(id)?.w.title || id))
      for (const l of to.w.layers || []) if (l.stackedOn) link(layers.get(l.stackedOn),'stack','Stacked on '+l.stackedOn+' · '+l.id)
    }
    // Keep unresolved cycles in one column after the acyclic part.
    const queue = group.filter(n=>!n.pending)
    let end = 0
    for (const n of queue) {
      end = Math.max(end,n.col+1)
      for (const next of n.next) {
        next.col = Math.max(next.col,n.col+1)
        if (!--next.pending) queue.push(next)
      }
    }
    const columns = []
    for (const n of group) {
      if (n.pending) n.col = end
      columns[n.col] ??= []
      columns[n.col].push(n)
    }
    const rows = Math.max(...columns.map(c=>c.length))
    columns.forEach((column,i)=>column.forEach((n,j)=>{
      n.x = 36+i*stride
      n.y = height+20+(j+(rows-column.length)/2)*pitch
    }))
    width = Math.max(width,columns.length*stride+12)
    height += rows*pitch
    nodes.push(...group)
  }
  const toolbar = el(content,'div',null,'graph-bar')
  el(toolbar,'h2','Topology')
  if (!nodes.length) return el(content,'p','No work recorded yet.','context')
  const scopeKey = project?.name ?? null
  const saved = graphView.last?.scopeKey===scopeKey?graphView.last:null
  const viewport = el(content,'div',null,'graph-window')
  const scene = el(viewport,'div',null,'graph-scene')
  const chart = document.createElementNS('http://www.w3.org/2000/svg','svg')
  chart.setAttribute('width',width)
  chart.setAttribute('height',height)
  chart.setAttribute('aria-hidden','true')
  scene.append(chart)
  for (const e of edges) {
    const {from,to,kind} = e
    const offset = {wait:0,trial:-14,stack:14}[kind]
    const x = from.x+cardWidth, y = from.y+cardHeight/2+offset
    const target = to.y+cardHeight/2+offset
    const line = document.createElementNS(chart.namespaceURI,'path')
    const lane = to.y-14+offset/2
    const path = to.col===from.col+1 ?
      `M${x} ${y} C${x+38} ${y} ${to.x-38} ${target} ${to.x} ${target}` :
      `M${x} ${y} H${x+22} V${lane} H${to.x-22} V${target} H${to.x}`
    line.setAttribute('d',path+` m-7 -4 l6 4 -6 4`)
    line.setAttribute('class','graph-edge graph-'+kind)
    chart.append(line)
    e.line = line
  }
  const legend = el(content,'div',null,'graph-legend')
  for (const [key,label] of [['wait','Dependency'],['trial','Provisional'],['stack','PR stack']])
    el(legend,'span',label,'graph-'+key)
  let current = nodes.find(n=>n.key===saved?.selection) || nodes[0]
  const fit = ()=>Math.min(1,viewport.clientWidth/width,viewport.clientHeight/height)
  let scale = Math.max(.72,fit()), x = 0, y = 0
  function center(n) {
    x = (viewport.clientWidth-width*scale)/2
    y = (viewport.clientHeight-height*scale)/2
    if (n && x<0) x = viewport.clientWidth/2-(n.x+cardWidth/2)*scale
    if (n && y<0) y = viewport.clientHeight/2-(n.y+cardHeight/2)*scale
  }
  function paint() {
    scene.style.transform = `translate(${x}px,${y}px) scale(${scale})`
    percent.textContent = Math.max(1,Math.round(100*scale))+'%'
    graphView.last = {scopeKey,selection:current.key,x,y,scale,width,height}
  }
  function zoomBy(factor) {
    const next = Math.max(fit(),Math.min(2,scale*factor))
    x += (viewport.clientWidth/2-x)*(1-next/scale)
    y += (viewport.clientHeight/2-y)*(1-next/scale)
    scale = next
    paint()
  }
  for (const [label,text,run] of [
    ['Zoom out','−',()=>zoomBy(.8)],['Zoom in','+',()=>zoomBy(1.25)],
    ['Fit graph','Fit',()=>{scale=fit();center();paint()}]
  ]) button(toolbar,text,run).setAttribute('aria-label',label)
  const percent = el(toolbar,'span',null,'graph-scale')
  function select(n,focus=false) {
    current = n
    for (const item of nodes) {
      item.button.setAttribute('aria-pressed',String(item===n))
      item.button.tabIndex = item===n?0:-1
    }
    for (const e of edges) e.line.classList.toggle('near',e.from===n || e.to===n)
    const {p,w} = n
    inspector.replaceChildren()
    const details = el(inspector,'div',null,'graph-details')
    el(details,'small',p.title+' · '+w.id)
    el(details,'h3',w.title)
    state(details,workRole(w),w.state)
    if (w.description) el(details,'p',w.description)
    if (w.blocked) el(details,'p',w.blocked,'reply')
    gates(details,p,w)
    function jump(target,label) {
      if (!target || target===n) return el(details,'small',label)
      button(details,label,()=>select(target,true)).className = 'relation'
    }
    for (const {from,label} of n.links) jump(from,label)
    for (const target of new Set(n.next)) jump(target,'Leads to '+target.w.title)
    for (const l of w.layers || []) {
      el(details,'b',[l.id,l.status,l.head?.slice(0,8)].filter(Boolean).join(' · '))
      changeLink(details,l)
    }
    const agent = w.activity?.agent
    if (agent) {
      const peers = nodes.filter(m=>m!==n && m.p===p && m.w.activity?.agent===agent)
      el(details,'small',peers.length?'Also with '+agent:agent)
      for (const m of peers) jump(m,m.w.title)
    }
    if (focus) {
      center(n)
      n.button.focus({preventScroll:true})
    }
    paint()
  }
  nodes.forEach((n,i)=>{
    const {p,w} = n
    const b = n.button = button(scene,'',()=>select(n))
    b.className = 'graph-node'
    b.dataset.work = w.id
    b.style.cssText = `left:${n.x}px;top:${n.y}px;width:${cardWidth}px;height:${cardHeight}px`
    el(b,'small',p.title+' · '+w.id)
    el(b,'b',w.title)
    state(b,workRole(w),[w.state,w.activity?.agent].filter(Boolean).join(' · '))
    b.onkeydown = event=>{
      const step = {ArrowLeft:-1,ArrowUp:-1,ArrowDown:1,ArrowRight:1}[event.key]
      if (!step || event.altKey || event.ctrlKey || event.metaKey) return
      event.stopPropagation()
      event.preventDefault()
      if (nodes[i+step]) select(nodes[i+step],true)
    }
  })
  viewport.onpointerdown = event=>{
    if (event.button || event.target.closest('button')) return
    const left = event.clientX-x, top = event.clientY-y
    viewport.setPointerCapture(event.pointerId)
    viewport.onpointermove = e=>{x=e.clientX-left;y=e.clientY-top;paint()}
    viewport.onlostpointercapture = ()=>{viewport.onpointermove=null}
  }
  if (saved?.selection===current.key && saved.width===width && saved.height===height) {
    x = saved.x
    y = saved.y
    scale = saved.scale
  } else center(current)
  select(current)
}

const views = new Map([
  ['#inbox', ['Inbox',home]],
  ['#work', ['Work',workView]],
  ['#reviews', ['Reviews',reviewWorkspace]],
  ['#topology', ['Topology',(lists,project)=>desktop.matches?graphView(lists,project):topologyView(lists)]],
])

const desktop = matchMedia('(min-width: 1080px)')
const rail = document.querySelector('#projects')
const metrics = document.querySelector('#metrics')
const inspector = document.querySelector('#inspector')
desktop.addEventListener('change',draw)

function metric(id,label,value,route,project) {
  const cell = el(metrics,'a')
  cell.href = route+suffix(project)
  cell.dataset.metric = id
  el(cell,'span',label)
  el(cell,'b',String(value))
  return cell
}

function activeAgents(p) {
  return [...new Map(p.work.filter(w=>w.activity && !complete(w) && w.state!=='scrapped')
    .map(w=>[agentKey(w.activity),w.activity])).values()]
}

function runningCount(projects) {
  return projects.filter(p=>!Number.isFinite(p.synced) || Date.now()/1000-p.synced<360)
    .flatMap(activeAgents).filter(a=>!a.stale && a.state==='running').length
}

function shell({Progress},project,active) {
  for (const pane of [rail,metrics,inspector]) pane.replaceChildren()
  if (!desktop.matches || !pages.length) return
  el(rail,'h2','Projects')
  for (const p of [null,...pages]) {
    const link = el(rail,'a')
    link.href = active+suffix(p)
    if (p===project) link.setAttribute('aria-current','page')
    el(link,'span',p?.title || 'All projects')
    const count = (p?[p]:pages).reduce((n,x)=>n+x.decisions.filter(d=>!answerFor(d)).length,0)
    if (count) el(link,'b',String(count)).title = 'Unanswered'
  }
  const help = el(rail,'div',null,'shortcuts')
  el(help,'small','Keyboard')
  for (const [keys,label] of [['1 – 4','Switch view'],['J / K','Next / previous'],['/','Search']]) {
    const line = el(help,'div')
    el(line,'kbd',keys)
    el(line,'span',label)
  }
  const work = Progress.flatMap(p=>p.work.filter(w=>w.state!=='scrapped'))
  const decisions = Progress.flatMap(p=>p.decisions)
  const agents = Progress.flatMap(activeAgents)
  metric('needs','Needs you',decisions.filter(d=>!answerFor(d) || d.escalation && answerFor(d).sent).length,'#inbox',project)
  metric('running','Running',runningCount(Progress),'#work',project)
  metric('blocked','Blocked',work.filter(w=>!complete(w) && (w.blocked || w.held || w.blockedBy?.length)).length,'#topology',project)
  metric('reviews','Ready to review',reviewRows({Progress}).length,'#reviews',project)
  const priced = agents.filter(a=>Number.isFinite(a.costUsd))
  const total = priced.reduce((sum,a)=>sum+a.costUsd,0)
  const cost = metric('cost','Agent cost',!priced.length?'Unavailable':Progress.length>1?'By project':
    usd.format(total)+(priced.length<agents.length?' partial':''),'#work',project)
  cost.title = 'Reported costs for active threads only. Select one project to see its subtotal.'
  el(inspector,'h2',project?.title || 'Across projects')
  for (const p of Progress) {
    const item = el(inspector,'div',null,'briefing')
    if (!project) el(item,'a',p.title).href = '#progress'+suffix(p)
    if (p.goal && project) el(item,'p',p.goal)
    if (p.next) {
      el(item,'strong','Next')
      el(item,'p',p.next)
    }
    if (Number.isFinite(p.synced)) el(item,'time',syncTime(p)).dataset.project = p.name
  }
}

document.addEventListener('keydown',event=>{
  if (!desktop.matches || busy || event.defaultPrevented || event.isComposing ||
      event.ctrlKey || event.metaKey || event.altKey || event.shiftKey ||
      event.target.closest?.('input,textarea,select,[contenteditable]') || document.querySelector('dialog[open]')) return
  const key = event.key
  const project = pages.find(p=>p.name===new URLSearchParams(location.hash.split('?')[1]).get('project'))
  if (/^[1-4]$/.test(key)) navigate([...views.keys()][Number(key)-1]+suffix(project))
  else if (key==='/') openBrowse('search',project)
  else if (key==='j' || key==='k') {
    const delta = key==='j'?1:-1
    if (stepReview(delta)) { event.preventDefault(); return }
    const pager = nav.querySelector('[aria-label="'+(delta>0?'Next':'Previous')+'"]')
    if (pager) pager.click()
    else {
      const rows = [...content.querySelectorAll('.message,.outcome')].filter(row=>row.offsetWidth)
      if (!rows.length) return
      const index = rows.findIndex(row=>row.contains(document.activeElement))
      const next = rows[index<0?(delta>0?0:rows.length-1):(index+delta+rows.length)%rows.length]
      if (!next.matches('a')) next.tabIndex = -1
      next.focus()
      next.scrollIntoView({block:'nearest'})
    }
  } else return
  event.preventDefault()
})

function draw() {
  refreshPager = null
  const [path,query] = location.hash.split('?')
  const name = new URLSearchParams(query).get('project')
  const project = pages.find(p=>p.name===name) || null
  const lists = queues(project?[project]:pages)
  document.title = 'Coordinator'
  for (const container of [scope,nav,content,tools]) container.replaceChildren()
  const reviewRoute = path==='#review' || path.startsWith('#review/')
  const active = path==='#progress' && project?'#work':reviewRoute?'#reviews':
    views.has(path)?path:'#inbox'
  shell(lists,project,active)
  const bar = document.querySelector('#views')
  bar.replaceChildren()
  for (const [route,[label]] of views) {
    const link = el(bar,'a',label)
    link.href = route+suffix(project)
    if (route===active) link.setAttribute('aria-current','page')
    link.onclick = event=>{
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
      event.preventDefault()
      navigate(link.hash)
    }
  }
  scopeHeading(project,['#history','#search','#confirm'].includes(path)?path:active)
  for (const [route,label] of [['search','Search'],['history','History']]) {
    const action = control(tools,label,route,()=>openBrowse(route,project))
    el(action,'span',label)
  }
  if (!pages.length) return el(content,'h2','Waiting for the first program')
  if (path==='#history' || path==='#search') {
    backToInbox(project)
    return browse(lists,project,path==='#history')
  }
  if (path==='#progress' && project) {
    backToInbox(null)
    const box = el(content,'article')
    el(box,'h2',project.title)
    return progress(box,project)
  }
  if (reviewRoute || path.startsWith(inboxRoute()+'/')) {
    const list = reviewRoute?lists.Review:lists.Inbox
    const index = path==='#review'?0:list.findIndex(x=>path.split('/')[1]===encodeURIComponent(x.id))
    if (list[index]) {
      backToInbox(project)
      return pageThrough(list,list[index],project,reviewRoute)
    }
    history.replaceState(null,'','#inbox'+suffix(project))
    return draw()
  }
  if (active==='#inbox') {
    const reserved = lists.Inbox.filter(({d})=>d.escalation)
    const focused = path==='#confirm'
    if (reserved.length || focused) {
      const filter = button(content,focused?'Show all decisions':'Needs T3 confirmation · '+reserved.length,
        ()=>navigate((focused?'#inbox':'#confirm')+suffix(project)))
      filter.id = 'focus-confirm'
      filter.setAttribute('aria-pressed',String(focused))
    }
  }
  views.get(active)[1](lists,project)
}
const signature = list => JSON.stringify(list.map(({synced,...p})=>p),
  (key,value)=>key==='activity' && value?{...value,at:undefined}:value)
async function load(force=false) {
  if (busy || (refresh && !force)) return
  refresh?.abort()
  const request = new AbortController()
  refresh = request
  const timeout = setTimeout(()=>request.abort(),45000)
  try {
    const res = await fetch('/board',{signal:request.signal})
    if (!res.ok) throw Error()
    const next = await res.json()
    if (request.signal.aborted) return
    const version = content.querySelector('.review-sheet')?.dataset.version
    if (!force && version && !reviewRows({Progress:next}).some(({p,w})=>JSON.stringify([p.name,w.id,w.key])===version)) {
      const actions = document.querySelector('.review-actions')
      actions.querySelector('.review-mark')?.remove()
      if (!actions.querySelector('.refresh-review')) {
        const refresh = button(actions,'Review changed · Refresh',()=>load(true),true)
        refresh.classList.add('refresh-review')
        actions.prepend(refresh)
      }
      return
    }
    const same = signature(next)===signature(pages)
    if (!force && !same && (document.querySelector('textarea:focus,input:focus,details[open],dialog[open]') ||
        [...document.querySelectorAll('video')].some(v=>!v.paused))) {
      stamp.replaceChildren()
      button(stamp,'Updates available · Refresh',()=>load(true))
      return
    }
    const oldest = Math.min(...next.map(p=>p.synced))
    const age = Math.floor((Date.now()/1000-oldest)/60)
    stamp.textContent = !next.length?'':age<1?'Synced just now':age<60?'Synced '+age+'m ago':age<1440?'Synced '+Math.floor(age/60)+'h ago':'Synced '+new Date(oldest*1000).toLocaleDateString()
    stamp.classList.toggle('stale',age>5)
    if (!force && same) {
      const times = new Map()
      pages.forEach((p,i)=>{
        p.synced = next[i].synced
        p.work.forEach((w,j)=>{
          if (w.activity) {
            w.activity.at = next[i].work[j].activity.at
            times.set(JSON.stringify([p.name,w.id]),w.activity.at)
          }
        })
      })
      const running = metrics.querySelector('[data-metric=running] b')
      if (running) {
        const scope = new URLSearchParams(location.hash.split('?')[1]).get('project')
        running.textContent = runningCount(pages.filter(p=>!scope || p.name===scope))
      }
      for (const time of content.querySelectorAll('time[data-observation]')) {
        const at = times.get(time.dataset.observation)
        if (!Date.parse(at)) continue
        time.dateTime = at
        time.textContent = ' · '+new Date(at).toLocaleString()
      }
      for (const time of document.querySelectorAll('time[data-project]'))
        time.textContent = syncTime(pages.find(p=>p.name===time.dataset.project))
      for (const age of content.querySelectorAll('[data-created]'))
        age.textContent = 'Thread age '+elapsed(Date.now()-Date.parse(age.dataset.created))
      return
    }
    recordActivity(pages,next)
    pages=next
  } catch {
    if (request!==refresh || busy) return
    stamp.textContent='Offline · reconnect to refresh'
    stamp.classList.add('stale')
    return
  } finally {
    clearTimeout(timeout)
    if (request===refresh) refresh = null
  }
  const focus = document.activeElement?.dataset.focus
  const patch = content.querySelector('.patch pre')
  const offset = patch?.scrollLeft
  draw()
  if (focus) {
    const target = document.querySelector('[data-focus="'+CSS.escape(focus)+'"]')
    if (target) {
      if (!target.matches('a,button')) target.tabIndex = -1
      target.focus({preventScroll:true})
    }
  }
  const updated = content.querySelector('.patch pre')
  if (patch && updated && patch.textContent===updated.textContent) updated.scrollLeft = offset
  return true
}
load(true)
let events
function connectBoard() {
  events?.close()
  if (document.hidden || !window.EventSource) return
  events = new EventSource('/events')
  events.onmessage = ()=>load()
}
connectBoard()
document.addEventListener('visibilitychange',connectBoard)
window.addEventListener('pagehide',()=>events?.close())
window.addEventListener('pageshow',event=>{ if (event.persisted) connectBoard() })
setInterval(()=>load(),20000)
