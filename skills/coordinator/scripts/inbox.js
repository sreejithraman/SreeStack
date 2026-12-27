const nav = document.querySelector('nav')
const content = document.querySelector('#content')
const notice = document.querySelector('#status')
const {decision,review,progress,clearDraft} = createViews(submit)
let pages = [], busy = false
async function submit(p, action, items, text = '') {
  if (busy) return
  busy = true
  const origin = content.querySelector('article')
  origin.setAttribute('aria-busy','true')
  const controls = origin.querySelectorAll('button:enabled,select:enabled,textarea:enabled')
  controls.forEach(b=>b.disabled=true)
  try {
    const response = await fetch('/reply', {method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({name:p.name,action,keys:items.map(i=>i.key),text})})
    if (!response.ok) throw Error(response.status === 409 ? 'This item changed. Refresh before replying.' : 'Could not save. Try again.')
    if (action !== 'seen') clearDraft(p,items[0])
    notice.classList.remove('error')
    notice.textContent = action === 'seen' ? 'Marked reviewed.' : 'Saved · waiting for T3 delivery'
    setTimeout(()=>{ if (notice.textContent.startsWith('Marked') || notice.textContent.startsWith('Saved')) notice.textContent='' },4500)
    await load(true)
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
const selected = new Map()
function queue(view,list,index) {
  const aside = el(content,'aside')
  aside.setAttribute('aria-label',view+' list')
  const pager = el(content,'div',null,'pager')
  const choose = i => {
    selected.set(view,list[i].id)
    draw()
    content.querySelector('h2').focus({preventScroll:true})
    window.scrollTo(0,0)
  }
  control(pager,'Previous','left',()=>choose(index-1)).disabled = index===0
  const jump = el(pager,'label',(index+1)+' / '+list.length,'jump')
  icon(jump,'right')
  const picker = el(jump,'select')
  picker.setAttribute('aria-label','Choose '+view+' item')
  picker.onchange = ()=>choose(picker.selectedIndex)
  control(pager,'Next','right',()=>choose(index+1)).disabled = index===list.length-1
  list.forEach(({p,title},i)=>{
    const b = button(aside,'',()=>choose(i))
    b.setAttribute('aria-current',i===index)
    el(b,'small',p.title)
    el(b,'span',title)
    el(picker,'option',(i+1)+'. '+p.title+' — '+title).selected = i===index
  })
}
const stamp = el(document.querySelector('header'),'span')
stamp.id = 'stamp'
const scope = document.querySelector('#scope')
const suffix = p => p?'?project='+encodeURIComponent(p.name):''
const messageURL = (id,p) => '#inbox/'+encodeURIComponent(id)+suffix(p)

function scopeHeading(project,route) {
  const choose = p=>navigate(route+suffix(p))
  const title = el(scope,'h2')
  const name = project?.title || 'Everything'
  if (pages.length && (!project || pages.length>1)) {
    const change = button(title,name,()=>{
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
          const label = item?.title || 'Everything'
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
    icon(change,'swap')
  } else title.textContent = name
  if (project) {
    const all = button(scope,'',()=>choose(null))
    icon(all,'left')
    all.append('Everything')
  }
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
  const target = content.querySelector('h2') || content.querySelector('.message[aria-current]') || nav.querySelector('[aria-pressed=true]')
  if (target?.tagName==='H2') target.tabIndex = -1
  target?.focus({preventScroll:true})
  window.scrollTo(0,0)
  if (target?.matches('.message')) target.scrollIntoView({block:'nearest'})
}
window.addEventListener('popstate',visit)

function inbox(list,project) {
  const messages = el(content,'div',null,'messages')
  for (const {id,p,d} of list) {
    const a = messageRow(messages,p,d,messageURL(id,project))
    a.onclick = event => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
      event.preventDefault()
      navigate(a.hash)
    }
    if (id===selected.get('Inbox')) a.setAttribute('aria-current','true')
  }
}
function letter(list,index,project) {
  const entry = list[index]
  selected.set('Inbox',entry.id)
  document.title = entry.d.question+' · Coordinator'
  const back = button(nav,'',()=>navigate('#inbox'+suffix(project),true))
  back.className = 'back'
  icon(back,'left')
  back.append('Inbox')
  if (list.length>1) {
    const steps = el(nav,'div',null,'steps')
    const open = i => navigate(messageURL(list[i].id,project),true)
    control(steps,'Previous','left',()=>open(index-1)).disabled = index===0
    el(steps,'span',(index+1)+' / '+list.length)
    control(steps,'Next','right',()=>open(index+1)).disabled = index===list.length-1
  }
  const article = el(content,'article',null,'letter')
  entry.render(article)
  article.querySelector('h2').tabIndex = -1
}
function draw() {
  const [path,query] = location.hash.split('?')
  const name = new URLSearchParams(query).get('project')
  const project = pages.find(p=>p.name===name) || null
  const lists = queues(project?[project]:pages)
  const view = path==='#review'?'Review':path==='#progress'?'Progress':'Inbox'
  const list = lists[view]
  document.title = 'Coordinator'
  scope.replaceChildren()
  nav.replaceChildren()
  content.replaceChildren()
  content.classList.toggle('split',view==='Review' && list.length>1)
  if (path.startsWith('#inbox/')) {
    const index = list.findIndex(x=>messageURL(x.id,project)===location.hash)
    if (index>=0) return letter(list,index,project)
    history.replaceState(null,'','#inbox'+suffix(project))
  }
  scopeHeading(project,'#'+view.toLowerCase())
  tabs(nav,view,{
    Inbox:lists.Inbox.length,
    Review:lists.Review.reduce((n,x)=>n+x.items.length,0)
  },label=>navigate('#'+label.toLowerCase()+suffix(project)))
  if (view==='Inbox') {
    const missed = (project?[project]:pages).flatMap(p=>(p.undelivered || []).map(r=>({p,r})))
    if (missed.length) {
      const panel = el(content,'details',null,'reply')
      el(panel,'summary','Not delivered · '+missed.length)
      for (const {p,r} of missed) {
        el(panel,'small',p.title+' · '+r.item+' changed')
        el(panel,'p',r.text)
      }
    }
  }
  if (!list.length) {
    const empty = el(content,'article',null,'empty')
    icon(empty,pages.length?'check':'Progress')
    el(empty,'h2',!pages.length?'Waiting for the first program':view==='Inbox'?'Nothing needs your decision':'All caught up')
    return
  }
  if (view==='Inbox') return inbox(list,project)
  if (view==='Progress') {
    if (project) return progress(el(content,'article'),project)
    const projects = el(content,'div',null,'projects')
    for (const p of pages) projectRow(projects,p,()=>navigate('#progress'+suffix(p)))
    return
  }
  const index = Math.max(0,list.findIndex(x=>x.id===selected.get(view)))
  selected.set(view,list[index].id)
  if (list.length>1) queue(view,list,index)
  const box = el(content,'article')
  list[index].render(box)
  if (list.length>1) {
    const top = el(box,'div',null,'item-nav')
    box.prepend(top)
    const project = box.querySelector('.kicker')
    if (project) top.append(project)
    top.append(content.querySelector('.pager'))
  }
  box.querySelector('h2').tabIndex = -1
}
const signature = list => JSON.stringify(list.map(({synced,...p})=>p))
async function load(force=false) {
  try {
    const res = await fetch('/board')
    if (!res.ok) throw Error()
    const next = await res.json()
    const oldest = Math.min(...next.map(p=>p.synced))
    const age = Math.floor((Date.now()/1000-oldest)/60)
    stamp.textContent = !next.length?'':age<1?'Synced just now':age<60?'Synced '+age+'m ago':age<1440?'Synced '+Math.floor(age/60)+'h ago':'Synced '+new Date(oldest*1000).toLocaleDateString()
    stamp.classList.toggle('stale',age>5)
    if (notice.textContent.startsWith('Offline')) notice.textContent=''
    if (!force && (busy || signature(next)===signature(pages) || document.querySelector('textarea:focus,details[open],dialog[open]') ||
        [...document.querySelectorAll('video')].some(v=>!v.paused))) return
    pages=next
  } catch {
    stamp.textContent='Offline'
    stamp.classList.add('stale')
    notice.classList.add('error')
    notice.textContent='Offline · reconnect to refresh or reply.'
    return
  }
  draw()
}
load(true)
setInterval(()=>load(),20000)
