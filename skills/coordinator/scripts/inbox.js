const nav = document.querySelector('nav')
const content = document.querySelector('#content')
const notice = document.querySelector('#status')
const {decision,review,progress,clearDraft} = createViews(submit)
let pages = [], busy = false
async function submit(p, action, items, text = '') {
  if (busy) return
  busy = true
  const origin = content.querySelector('article')
  const route = location.hash
  origin.setAttribute('aria-busy','true')
  const controls = origin.querySelectorAll('button:enabled,select:enabled,textarea:enabled,input:enabled')
  controls.forEach(b=>b.disabled=true)
  try {
    const response = await fetch('/reply', {method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({name:p.name,action,keys:items.map(i=>i.key),text})})
    if (!response.ok) throw Error(response.status === 409 ? 'This item changed. Refresh before replying.' : 'Could not save. Try again.')
    if (action !== 'seen') clearDraft(p,items[0])
    notice.classList.remove('error')
    notice.textContent = action === 'seen' ? 'Marked reviewed.' : 'Saved · check the inbox for delivery status'
    setTimeout(()=>{ if (notice.textContent.startsWith('Marked') || notice.textContent.startsWith('Saved')) notice.textContent='' },4500)
    if (await load(true) && action==='answer' && location.hash===route) {
      const project = pages.find(p=>p.name===new URLSearchParams(route.split('?')[1]).get('project'))
      const next = queues(project?[project]:pages).Inbox.find(x=>queueName(x)==='open' &&
        !(x.p.name===p.name && x.d.key===items[0].key))
      navigate(next?messageURL(next.id,project):'#inbox'+suffix(project),true)
      notice.textContent = 'Saved · check the inbox for delivery status'
    }
  } catch(e) {
    notice.classList.add('error')
    notice.textContent = e.message
  }
  finally {
    busy = false
    origin.removeAttribute('aria-busy')
    controls.forEach(b=>b.disabled=false)
  }
}
function queues(programs) {
  const lists = {Inbox:[],Review:[],Progress:[]}
  for (const p of programs) {
    for (const d of p.decisions) lists.Inbox.push({p,id:p.name+'/'+(d.id || d.key),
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
  navigate('#inbox'+suffix(project),true)
  if (localLater.has(key)) notice.textContent = 'Later is available only until you reload this page.'
}
window.addEventListener('storage',event=>{
  if (event.key && !event.key.startsWith(laterPrefix)) return
  if (event.key) localLater.delete(event.key)
  else localLater.clear()
  const toggle = content.querySelector('.later')
  if (toggle) {
    if (!event.key || toggle.dataset.key===event.key)
      toggle.textContent = event.newValue?'Bring back':'Later'
  } else if (content.querySelector('.hero') && !document.querySelector('dialog[open]')) draw()
})
const scope = document.querySelector('#scope')
const suffix = p => p?'?project='+encodeURIComponent(p.name):''
const messageURL = (id,p) => '#inbox/'+encodeURIComponent(id)+suffix(p)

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
  notice.textContent = ''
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
    a.onclick = event => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
      event.preventDefault()
      navigate(a.hash)
    }
    if (id===selected) a.setAttribute('aria-current','true')
  }
}
function backToInbox(project) {
  const back = button(nav,'',()=>navigate('#inbox'+suffix(project),true))
  back.className = 'back'
  icon(back,'left')
  back.append('Inbox')
}
function pageThrough(list,index,project,isReview) {
  const entry = list[index]
  const url = i=>isReview?'#review/'+encodeURIComponent(list[i].id)+suffix(project):messageURL(list[i].id,project)
  if (!isReview) selected = entry.id
  document.title = (entry.title || entry.d.question)+' · Coordinator'
  if (list.length>1) {
    const steps = el(nav,'div',null,'steps')
    control(steps,'Previous','left',()=>navigate(url(index-1),true)).disabled = index===0
    el(steps,'span',(index+1)+' / '+list.length)
    control(steps,'Next','right',()=>navigate(url(index+1),true)).disabled = index===list.length-1
  }
  const article = el(content,'article',null,isReview?'review':'letter')
  entry.render(article)
  if (!isReview && ['open','later'].includes(queueName(entry))) {
    const toggle = button(article.querySelector('.actions'),isLater(entry)?'Bring back':'Later',()=>toggleLater(entry,project))
    toggle.className = 'later'
    toggle.dataset.key = laterKey(entry)
  }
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
  el(head,'h2',open.length?'Needs you':confirmations.length?'Confirm in T3':sent.length?'Waiting for T3':'All caught up')
  if (open.length) {
    const start = button(head,'Review '+open.length,()=>navigate(messageURL(open[0].id,project)),true)
    icon(start,'arrow')
    inbox(content,open,project)
  } else if (!confirmations.length && !sent.length) el(content,'p',saved.length?'Your saved decisions are still waiting.':'Nothing needs your decision.','summary')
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
  const running = lists.Progress.filter(p=>p.work.some(w=>!complete(w) && w.state!=='scrapped'))
  const other = lists.Progress.filter(p=>!running.includes(p))
  if (running.length) {
    el(content,'h2','In flight','group')
    for (const p of running) showProject(content,p)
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

function draw() {
  const [path,query] = location.hash.split('?')
  const name = new URLSearchParams(query).get('project')
  const project = pages.find(p=>p.name===name) || null
  const lists = queues(project?[project]:pages)
  document.title = 'Coordinator'
  for (const container of [scope,nav,content,tools]) container.replaceChildren()
  scopeHeading(project,['#history','#search'].includes(path)?path:'#inbox')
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
  const reviewRoute = path==='#review' || path.startsWith('#review/')
  if (reviewRoute || path.startsWith('#inbox/')) {
    const list = reviewRoute?lists.Review:lists.Inbox
    const index = path==='#review'?0:list.findIndex(x=>path.split('/')[1]===encodeURIComponent(x.id))
    if (list[index]) {
      backToInbox(project)
      const group = reviewRoute?list:list.filter(x=>queueName(x)===queueName(list[index]))
      return pageThrough(group,group.indexOf(list[index]),project,reviewRoute)
    }
    history.replaceState(null,'','#inbox'+suffix(project))
  }
  home(lists,project)
}
const signature = list => JSON.stringify(list.map(({synced,...p})=>p))
let latestLoad = 0
async function load(force=false) {
  if (busy && !force) return
  const request = ++latestLoad
  try {
    const res = await fetch('/board')
    if (!res.ok) throw Error()
    const next = await res.json()
    if (request!==latestLoad || (busy && !force)) return
    const same = signature(next)===signature(pages)
    if (!force && !same && (document.querySelector('textarea:focus,input:focus,details[open],dialog[open]') ||
        [...document.querySelectorAll('video')].some(v=>!v.paused))) {
      stamp.replaceChildren()
      button(stamp,'Updates available · Refresh',()=>{ if (!busy) load(true) })
      return
    }
    const oldest = Math.min(...next.map(p=>p.synced))
    const age = Math.floor((Date.now()/1000-oldest)/60)
    stamp.textContent = !next.length?'':age<1?'Synced just now':age<60?'Synced '+age+'m ago':age<1440?'Synced '+Math.floor(age/60)+'h ago':'Synced '+new Date(oldest*1000).toLocaleDateString()
    stamp.classList.toggle('stale',age>5)
    if (notice.textContent.startsWith('Offline')) notice.textContent=''
    if (!force && same) {
      pages = next
      const time = content.querySelector('time[data-project]')
      if (time) time.textContent = syncTime(pages.find(p=>p.name===time.dataset.project))
      return
    }
    pages=next
  } catch {
    if (request!==latestLoad) return
    stamp.textContent='Offline'
    stamp.classList.add('stale')
    notice.classList.add('error')
    notice.textContent='Offline · reconnect to refresh or reply.'
    return
  }
  draw()
  return true
}
load(true)
setInterval(()=>load(),20000)
