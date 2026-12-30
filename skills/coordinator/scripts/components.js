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
  history:'M3 10a9 9 0 1 1 2 8M3 4v6h6M12 7v5l4 2',
  search:'M20 20l-5-5M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0',
  down:'M6 9l6 6 6-6',
  shared:'M3 5h18v12H3zM8 21h8M12 17v4',
  plus:'M12 5v14 M5 12h14',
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
function webLink(value) {
  const url = typeof value==='string'?value.replace(/^<(.+)>$/,'$1'):''
  return /^https?:\/\//i.test(url)?url:''
}
function changeLink(parent,layer) {
  const url = webLink(layer.url)
  if (!url) return
  const github = /^https:\/\/github\.com\/[^/]+\/[^/]+\/pull\/\d+\/?$/i.test(url)
  const link = el(parent,'a',(github?'View diff':'Open PR')+' · '+layer.id+' · '+layer.status,'resource')
  link.href = github?url.replace(/\/$/,'')+'/files':url
  link.target = '_blank'
  link.rel = 'noreferrer'
  icon(link,'link')
}

function patch(parent,diff,inline=false) {
  const panel = el(parent,inline?'div':'details',null,'patch')
  el(panel,inline?'b':'summary','Attached diff')
  const code = el(panel,'pre')
  code.tabIndex = 0
  for (const line of diff.split('\n')) {
    const style = line.startsWith('+')?'add':line.startsWith('-')?'remove':''
    el(code,'span',line+'\n',style)
  }
}

function evidence(parent,item,inline=false) {
  for (const layer of item.layers || []) changeLink(parent,layer)
  if (item.diff) patch(parent,item.diff,inline)
  if (item.media?.length) {
    const gallery = el(parent,'div',null,'gallery')
    for (const m of item.media) {
      const f = el(gallery,'figure')
      const url = '/media/'+m.file
      if (recording(m.file)) {
        const video = el(f,'video')
        video.controls = video.playsInline = true
        video.preload = f.closest('details')?'none':'metadata'
        video.src = url
        video.setAttribute('aria-label',m.caption || 'Recording')
      } else {
        const b = button(f,'',()=>zoom(url,m.caption || 'Evidence'))
        b.setAttribute('aria-label','Expand '+(m.caption || 'image'))
        const img = el(b,'img')
        img.loading = 'lazy'
        img.src = url
        img.alt = m.caption || 'Evidence'
      }
      if (m.caption) el(f,'figcaption',m.caption)
    }
  }
  callout(parent,'Reply',item.explanation)
}
function more(parent,item,notes=[],inline=false) {
  const links = [...item.results||[], ...item.evidence||[], ...item.links||[]]
    .map(link=>({...link,url:webLink(link.url)})).filter(link=>link.url)
  if (!notes.some(Boolean) && !links.length) return
  const panel = el(parent,inline?'div':'details',null,'more')
  if (!inline) icon(el(panel,'summary','Details'),'right')
  for (const note of notes) if (note) el(panel,'p').append(note)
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
function optionMedia(d,option) {
  const file = option.image?.split('/').pop()
  return file && d.media?.find(m=>m.file===file)
}
const answerFor = d => d.replies?.findLast(r=>r.action==='answer')
const decisionTime = value => new Date(/^\d{4}-\d{2}-\d{2}$/.test(value)?value+'T00:00:00':value)
function choices(box,d,selection,pick) {
  const options = el(box,'div',null,'choices')
  options.setAttribute('role','radiogroup')
  options.setAttribute('aria-label',d.question)
  const actions = el(box,'div',null,'actions')
  if (!d.options?.length) return
  const saved = answerFor(d)
  const send = !saved && button(actions,'Choose an option',()=>pick(d.options[selection.index]),true)
  if (send) send.disabled = true
  for (const [index,o] of d.options.entries()) {
    const choice = el(options,'div',null,'choice')
    const label = el(choice,'label')
    const radio = el(label,'input')
    radio.type = 'radio'
    radio.name = 'choice'
    const name = el(label,'b',o.label)
    if (o.recommended) el(name,'span','Recommended','recommended')
    const photo = optionMedia(d,o)
    if (photo) evidence(choice,{media:[{...photo,caption:photo.caption || o.label}]})
    el(choice,'small',o.effect)
    if (!o.reversible) el(choice,'em','Hard to undo')
    if (saved) {
      radio.disabled = true
      radio.checked = saved.text===o.label
      continue
    }
    radio.onchange = ()=>{
      selection.index = index
      send.textContent = o.label
      send.disabled = false
    }
    if (selection.index===index || (selection.index==null && o.recommended && o.reversible)) {
      radio.checked = true
      radio.onchange()
    }
  }
}
function messageRow(parent,p,d,url) {
  const a = el(parent,'a',null,'message')
  a.href = url
  const body = el(a,'div')
  heading(body,p.title)
  el(body,'h3',d.question)
  const pending = answerFor(d)
  const preview = d.explanation || d.recommendation || d.options?.find(o=>o.recommended)?.label || (!d.context?.length && p.goal)
  if (pending) {
    el(body,'p',pending.text,'preview')
    if (!pending.sent) el(body,'p','Waiting for T3 delivery','pending')
    if (!d.escalation) el(body,'p','Confirm reserved actions in T3','pending')
  } else {
    for (const text of new Set([d.context?.[0],preview])) {
      if (text) el(body,'p',text,'preview')
    }
  }
  if (!d.date && !d.media?.length) return a
  const side = el(a,'div',null,'attachments')
  if (d.date) {
    const time = el(side,'time',decisionTime(d.date).toLocaleDateString(undefined,{month:'short',day:'numeric'}))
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
  shared: {icon:'shared',label:'Ready to try'},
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
  if (w.state==='shown') return 'shared'
  if (w.active ?? ['building','in-review','ready'].includes(w.state)) return 'active'
  return 'waiting'
}
function state(parent,role,text=roles[role].label) {
  const label = el(parent,'span',null,'state '+role)
  icon(label,roles[role].icon)
  label.append(text)
}
function totals(p) {
  const rows = p.work.filter(w=>w.state!=='scrapped')
  const count = role=>rows.filter(w=>workRole(w)===role).length
  return {
    total:rows.length, done:count('finished'), active:count('active'), shared:count('shared'),
    blocked:count('blocked'), held:count('decision'), waiting:count('waiting'),
    decisions:p.decisions.length, reviews:rows.filter(w=>complete(w) && !w.seen).length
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
function breakdown(parent,t) {
  const line = el(parent,'span',null,'breakdown')
  el(line,'strong',t.done+' of '+t.total+' completed')
  const rest = [[t.shared,'ready to try'],[t.active,'active'],[t.blocked,'blocked'],
    [t.held,'on hold'],[t.waiting,'waiting']].filter(([n])=>n).map(pair=>pair.join(' ')).join(' · ')
  if (rest) el(line,'small',rest)
}
function projectRow(parent,p,open) {
  const row = button(parent,'',open)
  row.className = 'drill'
  const text = el(row,'span')
  const title = el(text,'span',null,'row')
  el(title,'b',p.title)
  const t = totals(p)
  const role = t.blocked?'blocked':t.held?'decision':t.active?'active':t.shared?'shared':
    t.done && t.done===t.total?'finished':'waiting'
  state(title,role)
  if (t.total) breakdown(text,t)
  const reason = p.work.find(w=>w.blocked)?.blocked
  el(text,'span',reason || p.next || p.goal,'summary')
  if (reason && p.next && p.next!==reason) el(text,'span',p.next,'summary')
  icon(row,'right')
}

const syncTime = p => 'Synced '+new Date(p.synced*1000).toLocaleString()
function createViews(submit) {
  const drafts = new Map()
  const selections = new Map()
  function clearDraft(p,item) {
    const key = p.name + '/' + item.key
    drafts.delete(key)
    selections.delete(key)
  }
  function respond(parent,p,item,decision) {
    for (const r of item.replies || []) {
      const note = el(parent,'div',null,'reply')
      el(note,'small',r.sent?'Sent to T3':'Saved · awaiting delivery')
      el(note,'p',r.text)
    }
    if (decision && answerFor(item)) {
      el(parent,'p','To change your answer, reply directly in T3.','pending')
      return
    }
    const id = p.name + '/' + item.key
    if (!decision) {
      const feedback = el(parent,'details',null,'feedback')
      feedback.open = Boolean(drafts.get(id))
      const summary = el(feedback,'summary')
      icon(summary,'plus')
      summary.append('Feedback')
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
        if (toggle && field.parentElement.hidden) toggle.click()
        field.value = reply.text
        drafts.set(id,reply.text)
        field.focus()
      })
    }
    const field = composer(parent,decision,drafts.get(id),text=>drafts.set(id,text),
      (action,text)=>submit(p,action,[item],text))
    let toggle
    if (decision && item.options?.length) {
      const form = field.parentElement
      form.hidden = !field.value
      toggle = button(parent.querySelector('.actions'),'Ask or reply',()=>{
        form.hidden = !form.hidden
        toggle.setAttribute('aria-expanded',!form.hidden)
        if (!form.hidden) field.focus()
      })
      toggle.className = 'ask'
      toggle.setAttribute('aria-expanded',!form.hidden)
    }
  }
  function decision(box,p,d) {
    heading(box,p.title)
    el(box,'h2',d.question)
    const [lead,...background] = d.context || []
    const summary = lead || (!d.media?.length && p.goal)
    if (summary) el(box,'p',summary,'context')
    const attached = new Set(d.options?.map(o=>optionMedia(d,o)))
    evidence(box,{...d,media:d.media?.filter(m=>!attached.has(m))})
    more(box,d,[...new Set([...background,p.goal])].filter(text=>text!==summary),true)
    const gates = d.blocks?.map(b=>[p.work.find(w=>w.id===b.id)?.title || b.id,b.phase].filter(Boolean).join(' · '))
    if (gates?.length) callout(box,'What this blocks',gates.join('\n'))
    callout(box,'Recommendation',d.recommendation)
    callout(box,'While you decide',d.meanwhile)
    el(box,'p',d.escalation?'Confirm this action in T3.':'Confirm reserved actions in T3.','pending')
    const key = p.name + '/' + d.key
    if (!selections.has(key)) selections.set(key,{})
    choices(box,d,selections.get(key),o=>{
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
    const t = totals(p)
    const overview = el(box,'div',null,'overview')
    if (t.total) {
      breakdown(overview,t)
    } else el(overview,'p','No work items yet','context')
    callout(box,'Next',p.next)
    const groups = {'Needs you':['decision'],Blocked:['blocked'],'In progress':['active'],
      Waiting:['waiting'],Previews:['shared'],Completed:['finished']}
    for (const [group,roles] of Object.entries(groups)) {
      const rows = included.filter(w=>roles.includes(workRole(w)))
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
    const synced = document.createElement('time')
    synced.dataset.project = p.name
    synced.textContent = syncTime(p)
    more(box,p,[p.goal,synced])
  }
  function hasOverride(p,d) {
    const key = p.name + '/' + d.key
    const index = selections.get(key)?.index
    return Boolean(drafts.get(key)) || (index!=null && index!==d.batchChoice)
  }
  return {decision,review,progress,clearDraft,hasOverride,respond}
}
