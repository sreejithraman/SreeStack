const el = (parent, tag, text, cls) => {
  const node = document.createElement(tag)
  if (text) node.textContent = text
  if (cls) node.className = cls
  parent.append(node)
  return node
}
function button(parent, label, run, primary) {
  const b = el(parent, 'button', label, primary ? 'primary' : '')
  b.onclick = run
  return b
}
const icons = {
  decision:'M6 18H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-7l-6 4z M12 8v3m0 3v.1',
  review:'M2 12Q12 -3 22 12Q12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  active:'M3 12h4l3-8 4 16 3-8h4',
  blocked:'M5 5l14 14 M12 2a10 10 0 1 1 0 20 10 10 0 1 1 0-20',
  swap:'M4 8h16l-5-5 M20 16H4l5 5',
  plus:'M12 5v14 M5 12h14',
  Progress: 'M4 20v-6 M12 20V4 M20 20V9',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  right: 'M9 5l7 7-7 7', left: 'M15 5l-7 7 7 7',
  check: 'M4 12l5 5L20 6', close:'M6 6l12 12M18 6 6 18',
  link: 'M8 16 20 4M10 4h10v10 M4 8v12h12',
  dot:'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0',
}
function icon(parent, name) {
  const ns = 'http://www.w3.org/2000/svg'
  const svg = document.createElementNS(ns,'svg')
  for (const [k,v] of Object.entries({viewBox:'0 0 24 24',width:17,height:17,fill:'none',
    stroke:'currentColor','stroke-width':1.8,'stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':true}))
    svg.setAttribute(k,v)
  const path = document.createElementNS(ns,'path')
  path.setAttribute('d',icons[name])
  svg.append(path)
  parent.append(svg)
}
function control(parent,label,symbol,run) {
  const b = button(parent,'',run)
  b.setAttribute('aria-label',label)
  icon(b,symbol)
  return b
}
function callout(parent,title,text) {
  if (!text) return
  const panel = el(parent,'div',null,'callout')
  const heading = el(panel,'strong')
  heading.append(title)
  el(panel,'p',text)
}
function zoom(url,caption) {
  const dialog = document.querySelector('dialog')
  dialog.replaceChildren()
  dialog.classList.remove('actual')
  const row = el(dialog,'div',null,'row')
  el(row,'p',caption)
  control(row,'Close image','close',()=>dialog.close())
  const toggle = button(dialog,'',()=>dialog.classList.toggle('actual'))
  toggle.setAttribute('aria-label','Toggle original size')
  const img = el(toggle,'img')
  img.src = url
  img.alt = caption
  dialog.showModal()
}
const recording = file => /\.(mp4|mov|webm)$/.test(file)
function evidence(parent,item) {
  if (item.media?.length) {
    const gallery = el(parent,'div',null,'gallery')
    for (const m of item.media) {
      const f = el(gallery,'figure')
      const url = '/media/'+m.file
      if (recording(m.file)) {
        const video = el(f,'video')
        video.controls = video.playsInline = true
        video.preload = 'metadata'
        video.src = url
        video.setAttribute('aria-label',m.caption || 'Recording')
      } else {
        const b = button(f,'',()=>zoom(url,m.caption || 'Evidence'))
        b.setAttribute('aria-label','Expand '+(m.caption || 'image'))
        const img = el(b,'img')
        img.src = url
        img.alt = m.caption || 'Evidence'
      }
      if (m.caption) el(f,'figcaption',m.caption)
    }
  }
  callout(parent,'Reply',item.explanation)
}
function more(parent,item,notes=[],inline=false) {
  const links = [...item.results||[], ...item.evidence||[], ...item.links||[]].filter(link=>/^https?:\/\//i.test(link.url))
  if (!notes.some(Boolean) && !links.length) return
  const panel = el(parent,inline?'div':'details',null,'more')
  if (!inline) icon(el(panel,'summary','Details'),'right')
  for (const note of notes) if (note) el(panel,'p',note)
  for (const link of links) {
    const a = el(panel,'a',link.label || link.url,'resource')
    a.href = link.url
    a.target = '_blank'
    a.rel = 'noreferrer'
    icon(a,'link')
  }
}
function composer(parent,decision,draft,save,send) {
  const form = el(parent,'div',null,'composer')
  const field = el(form,'textarea')
  field.rows = 2
  field.placeholder = decision ? 'Ask a question or reply…' : 'What would you change?'
  field.setAttribute('aria-label',field.placeholder)
  field.value = draft || ''
  field.oninput = () => save(field.value)
  const row = el(form,'div',null,'row')
  const post = action => field.value.trim() ? send(action,field.value.trim()) : field.focus()
  if (decision) button(row,'Ask',()=>post('question')).className='plain'
  button(row,decision?'Answer':'Send',()=>post(decision?'answer':'feedback'),true)
  return field
}
function heading(parent,title) {
  el(parent,'p',title,'kicker')
}
function choices(box,items,pick) {
  const options = el(box,'div',null,'choices')
  for (const o of items) {
    const choice = button(options,'',()=>pick(o))
    choice.className = o.recommended?'choice best':'choice'
    const label = el(choice,'b',o.label)
    if (o.recommended) {
      el(label,'span','Recommended','sr-only')
      choice.title = 'Recommended'
    }
    el(choice,'small',o.effect)
    if (!o.reversible) el(choice,'em','Hard to undo')
    icon(choice,'arrow')
  }
}
function messageRow(parent,p,d,url) {
  const a = el(parent,'a',null,'message')
  a.href = url
  const body = el(a,'div')
  heading(body,p.title)
  el(body,'h3',d.question)
  const preview = d.explanation || d.context?.[0] || p.goal
  if (preview) el(body,'p',preview,'preview')
  if (!d.date && !d.media?.length) return a
  const side = el(a,'div',null,'attachments')
  if (d.date) {
    const time = el(side,'time',new Date(d.date).toLocaleDateString(undefined,{month:'short',day:'numeric'}))
    time.dateTime = d.date
  }
  if (d.media?.length) {
    const photo = d.media.find(m=>!recording(m.file))
    if (photo) {
      const img = el(side,'img')
      img.loading = 'lazy'
      img.alt = photo.caption || 'Image'
      img.src = '/media/'+photo.file
    } else el(side,'span',d.media.length===1?'Video':d.media.length+' videos')
  }
  return a
}

const roles = {
  decision: {icon:'decision',label:'Needs you'},
  review: {icon:'review',label:'Optional review'},
  active: {icon:'active',label:'In progress'},
  finished: {icon:'check',label:'Completed'},
  waiting: {icon:'dot',label:'Waiting'},
  blocked: {icon:'blocked',label:'Blocked'}
}
const complete = w => ['done','landed'].includes(w.state)
function workRole(w) {
  if (complete(w)) return 'finished'
  if (w.held) return 'decision'
  if (w.blocked) return 'blocked'
  if (w.blockedBy?.length) return 'waiting'
  if (w.active ?? ['building','shown','in-review','ready'].includes(w.state)) return 'active'
  return 'waiting'
}
function state(parent,role,text=roles[role].label) {
  const label = el(parent,'span',null,'state '+role)
  icon(label,roles[role].icon)
  label.append(text)
}
function totals(p) {
  const rows = p.work.filter(w=>w.state!=='scrapped')
  const done = rows.filter(complete)
  return {
    total:rows.length, done:done.length, active:rows.filter(w=>workRole(w)==='active').length,
    decisions:p.decisions.length, reviews:done.filter(w=>!w.seen).length
  }
}
function tabs(parent,view,counts,select) {
  for (const [name,role] of [['Inbox','decision'],['Review','review'],['Progress','']]) {
    const tab = button(parent,name,()=>select(name))
    tab.className = role
    if (counts[name]) el(tab,'span',String(counts[name]),'count')
    tab.setAttribute('aria-pressed',name===view)
  }
}
function breakdown({total,done,active}) {
  return done+' done · '+active+' active · '+(total-done-active)+' waiting'
}
function metric(parent,role,value,description) {
  const b = control(parent,description,roles[role].icon,event=>event.currentTarget.focus())
  b.className = 'metric '+role
  b.append(value)
  el(b,'span',description,'hint').setAttribute('aria-hidden','true')
  b.onkeydown = event=>{ if (event.key==='Escape') b.blur() }
}
function metrics(parent,t) {
  const list = el(parent,'div',null,'metrics')
  if (t.decisions) metric(list,'decision',String(t.decisions),t.decisions===1?'1 decision':t.decisions+' decisions')
  if (t.reviews) metric(list,'review',String(t.reviews),t.reviews+' to review')
  if (t.total) metric(list,'finished',t.done+'/'+t.total,breakdown(t))
}
function meter(parent,t) {
  if (!t.total) return
  const track = el(parent,'div',null,'track')
  const progress = el(track,'progress')
  progress.max = t.total
  progress.value = t.done
  progress.setAttribute('aria-label','Completed outcomes')
  progress.setAttribute('aria-valuetext',breakdown(t))
  if (t.active) {
    const segment = el(track,'span',null,'active')
    segment.style.left = 100*t.done/t.total+'%'
    segment.style.width = 100*t.active/t.total+'%'
  }
}
function projectRow(parent,p,open) {
  const row = el(parent,'div',null,'project')
  const drill = button(row,'',open)
  drill.className = 'drill'
  el(drill,'span',p.title)
  icon(drill,'right')
  const t = totals(p)
  metrics(row,t)
  meter(row,t)
}

function createViews(submit) {
  const drafts = new Map()
  function clearDraft(p,item) { drafts.delete(p.name + '/' + item.key) }
  function respond(parent,p,item,decision) {
    for (const r of item.replies || []) {
      const note = el(parent,'div',null,'reply')
      el(note,'small',r.sent?'Sent to T3':'Saved · awaiting delivery')
      el(note,'p',r.text)
      if (r.action==='answer') el(note,'small','Confirm reserved actions in T3')
    }
    const id = p.name + '/' + item.key
    if (!decision) {
      const feedback = el(parent,'details',null,'feedback')
      feedback.open = Boolean(drafts.get(id))
      const toggle = el(feedback,'summary')
      icon(toggle,'plus')
      toggle.append('Feedback')
      feedback.addEventListener('toggle',()=>{
        if (feedback.open && feedback.matches(':focus-within')) field.focus()
      })
      parent = feedback
    }
    for (const reply of p.undelivered || []) {
      if (reply.item!==item.id || (reply.action==='feedback')===decision) continue
      const note = el(parent,'div',null,'reply')
      el(note,'small','Not delivered · item changed')
      el(note,'p',reply.text)
      button(note,'Edit reply',()=>{
        if (field.value && !confirm('Replace this draft?')) return
        field.value = reply.text
        drafts.set(id,reply.text)
        field.focus()
      })
    }
    const field = composer(parent,decision,drafts.get(id),text=>drafts.set(id,text),
      (action,text)=>submit(p,action,[item],text))
  }
  function decision(box,p,d) {
    heading(box,p.title)
    el(box,'h2',d.question)
    const [lead,...background] = d.context || []
    const summary = lead || (!d.media?.length && p.goal)
    if (summary) el(box,'p',summary,'context')
    evidence(box,d)
    const notes = [...new Set([...background,p.goal,d.meanwhile,d.recommendation])]
    more(box,d,notes.filter(text=>text!==summary),true)
    choices(box,d.options || [],o=>{
      if (o.reversible || confirm('Confirm this choice? '+o.label+' — '+o.effect))
        submit(p,'answer',[d],o.label)
    })
    respond(box,p,d,true)
  }
  function work(parent,p,w,review) {
    const section = el(parent,'section')
    if (review) {
      const row = el(section,'div',null,'row')
      el(row,'h3',w.title)
      const b = control(row,'Mark reviewed: '+w.title,'check',()=>submit(p,'seen',[w]))
      b.className='seen'
      b.title='Mark reviewed'
    }
    if (!review && w.description) el(section,'p',w.description,'context')
    if (w.blocked || w.blockedBy?.length) el(section,'p',w.blocked || 'Waiting on '+w.blockedBy.join(', '),'reply')
    evidence(section,w)
    const tools = el(section,'div',null,'tools')
    more(tools,w,review?[w.description]:[])
    if (complete(w)) respond(tools,p,w,false)
  }
  function review(box,p,batch) {
    if (batch.items[0].repo && batch.items[0].repo !== p.title) heading(box,p.title)
    el(box,'h2',batch.title)
    if (batch.items.length>1) {
      const mark = button(box,'Mark all reviewed',()=>submit(p,'seen',batch.items),true)
      mark.dataset.batch = ''
    }
    for (const w of batch.items) work(box,p,w,true)
  }
  function progress(box,p) {
    const included = p.work.filter(w=>w.state!=='scrapped')
    const done = included.filter(complete)
    const t = totals(p)
    const overview = el(box,'div',null,'overview')
    if (t.total) {
      el(overview,'p',breakdown(t),'breakdown')
      meter(overview,t)
    } else el(overview,'p','No work items yet','context')
    callout(box,'Next',p.next)
    for (const [group,rows] of [['Remaining',included.filter(w=>!complete(w))],['Completed',done]]) {
      if (!rows.length) continue
      el(box,'p',group,'eyebrow')
      for (const w of rows) {
        const detail = el(box,'details')
        const summary = el(detail,'summary')
        const role = workRole(w)
        const showState = role==='active' || (role==='waiting' && !w.blockedBy?.length && ['planned','unknown'].includes(w.state))
        const label = showState ? w.state[0].toUpperCase()+w.state.slice(1).replaceAll('-',' ') : undefined
        state(summary,role,label)
        el(summary,'span',w.title)
        icon(summary,'right')
        work(detail,p,w,false)
      }
    }
    more(box,p,[p.goal,'Synced '+new Date(p.synced*1000).toLocaleString()])
  }
  return {decision,review,progress,clearDraft}
}
