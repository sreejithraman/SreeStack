// Local fixtures only. This page has no board or reply transport.
const sample = {
  name:'library',title:'Photo library',next:'Test a full restore on another phone.',
  synced:Date.now()/1000,
  decisions:[
    {key:'access',question:'Who can open a shared album?',context:['A single rule applies to iPhone and web.'],
      replies:[],options:[
        {label:'Invited people only',effect:'Guests sign in to view photos.',recommended:true,reversible:true},
        {label:'Anyone with the link',effect:'A forwarded link gives others access.',reversible:false}
      ]},
    {key:'backup',question:'Delete originals after upload?',context:['All 12 albums uploaded. The restore is untested.'],
      replies:[],options:[
        {label:'Keep both copies',effect:'Photos remain available offline.',recommended:true,reversible:true},
        {label:'Delete local copies',effect:'Frees 2 GB of space.',reversible:false}
      ]}
  ],
  work:[
    {title:'Share albums',state:'building',held:true,key:'access'},
    {title:'Remove originals',state:'planned',held:true,key:'backup'},
    {title:'Verify restore',state:'building'},
    {title:'Monthly gallery',state:'done',description:'Browse one month at a time.'},
    {title:'Full-size previews',state:'landed',description:'Expand a photo to view it at full size.'},
    {title:'Offline thumbnails',state:'done',seen:true},
    {title:'Album search',state:'landed',seen:true}
  ]
}
const panel = document.querySelector('#content')
const nav = document.querySelector('nav')
const notice = document.querySelector('#status')
let program,views
function reset() {
  program = structuredClone(sample)
  program.work.forEach((item,i)=>{
    item.key = 'work-'+(item.key || i)
    item.replies = []
  })
  views = createViews(simulate)
  show('Progress')
}
function simulate(p,action,items,text) {
  if (action==='seen') {
    items.forEach(item=>item.seen=true)
    show('Review')
  } else {
    const item = items[0]
    views.clearDraft(p,item)
    if (action==='answer') {
      p.decisions = p.decisions.filter(d=>d!==item)
      const row = p.work.find(w=>w.key==='work-'+item.key)
      row.held = false
      row.state = 'building'
      show('Inbox')
    }
  }
  notice.textContent = 'Sample only · '+(text || 'Reviewed')
}
function show(view,detail) {
  panel.replaceChildren()
  nav.replaceChildren()
  notice.textContent = ''
  const counts = totals(program)
  tabs(nav,view,{Inbox:counts.decisions,Review:counts.reviews},name=>show(name))
  if (view==='Progress') {
    if (!detail) return projectRow(panel,program,()=>show(view,true))
    button(panel,'Back to projects',()=>show(view))
    return views.progress(el(panel,'article'),program)
  }
  if (view==='Inbox') {
    if (!counts.decisions) return el(panel,'p','No decisions waiting')
    if (detail) {
      button(panel,'Back to Inbox',()=>show(view))
      return views.decision(el(panel,'article',null,'letter'),program,detail)
    }
    const list = el(panel,'div',null,'messages')
    for (const d of program.decisions) {
      const row = messageRow(list,program,d,'#'+d.key)
      row.onclick = e=>{e.preventDefault();show(view,d)}
    }
    return
  }
  const items = program.work.filter(w=>complete(w) && !w.seen)
  if (items.length) views.review(el(panel,'article'),program,{title:program.title,items})
  else el(panel,'p','All reviewed')
}
for (const [role,description] of Object.entries({
  decision:'Only you can decide',review:'Feedback on finished work',
  active:'Work underway',finished:'Counts toward completion',
  waiting:'Planned or paused',blocked:'An obstacle needs attention'
})) {
  const row = el(document.querySelector('#roles-list'),'div',null,'row')
  state(row,role)
  el(row,'small',description)
}
for (const step of [1,2,3,4,6]) {
  const item = el(document.querySelector('.rhythm div'),'span')
  const swatch = el(item,'i')
  swatch.style.width = 'var(--space-'+step+')'
  item.append(getComputedStyle(swatch).width)
}
document.querySelector('#reset').onclick = reset
reset()
