'use strict';
const $ = (sel, root=document) => root.querySelector(sel);
const $$ = (sel, root=document) => [...root.querySelectorAll(sel)];
const root = $('#app');
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const same = (a,b) => String(a) === String(b);
const unique = arr => [...new Set(arr.filter(v => v != null && v !== ''))];
const total = arr => arr.reduce((a,b)=>a+Number(b||0),0);
const percent = (a,b) => b ? Math.round(a*100/b) : 0;
const val = (id, fallback='') => document.getElementById(id)?.value ?? fallback;
const eID = v => encodeURIComponent(String(v));
const NAV = ['Dashboard','Learn','Subjects','Practice','PYQs','Mock Tests','Revision','Study Planner','Analytics','AI Tutor','Settings'];
const routeKey = name => name.toLowerCase().replaceAll(' ','-');
const ROUTES = Object.fromEntries(NAV.map(name=>[routeKey(name),name]));
const paths = [
'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
'M3 5q5-2 9 1 4-3 9-1v14q-4-2-9 1-5-3-9-1z M12 6v14',
'M3 7l9-4 9 4-9 4z M3 12l9 4 9-4 M3 17l9 4 9-4',
'M14 5l5 5 M3 21l5-1L21 7l-5-5L3 15z',
'M5 3h11l3 3v15H5z M8 9h8 M8 13h8 M8 17h6',
'M8 3h8 M12 3v3 M18 7l2-2 M12 11v4l3 1 M20 14a8 8 0 1 1-16 0 8 8 0 0 1 16 0',
'M3 10a9 9 0 1 1 1 8 M3 4v6h6 M12 8v5l3 2',
'M3 5h18v16H3z M7 3v4 M17 3v4 M3 10h18 M7 14h3 M13 14h4',
'M3 3v18h18 M7 17v-5 M12 17V8 M17 17V5',
'M3 4h18v13H9l-6 4z M7 9h10 M7 12h6',
'M4 6h16 M4 12h16 M4 18h16 M8 3v6 M16 9v6 M9 15v6'
];
function icon(i){return '<svg class="icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[i]+'"/></svg>'}
let state=null, authMode='login', runView=null, timer=null, feedback=null, lastFeedbackId=null, tutorResult=null, noticeTimer=null, routeChanging=false, timeSaving=Promise.resolve(), saveLater=null, pendingDraft=null, lastInteraction=Date.now();
let filters={subject:'',topic:'',difficulty:'',type:'',year:'',source:'',weak:false};
let questionPage=0, tutorText='', tutorMode='hint';
const objRows = obj => Object.entries(obj || {});
const dateKey = (date=new Date()) => new Intl.DateTimeFormat('en-CA',{timeZone:state?.settings?.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone,year:'numeric',month:'2-digit',day:'2-digit'}).format(date);
function addDays(key,delta){const d=new Date(key+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+delta);return d.toISOString().slice(0,10)}
const findQ = id => state.questions.find(q=>same(q.id,id));
const findT = id => state.topics.find(t=>same(t.id,id));
const subjects = () => unique(state.topics.map(t=>t.subject));
const progress = id => state.progress?.[id] || {levels:[],mastered:false};
function phasePath(){const parts=location.hash.slice(1).split('/');try{return parts.map(decodeURIComponent)}catch{return ['dashboard']}}
function go(path){if(location.hash==='#'+path){render()}else location.hash=path}
function notify(message){$('#toast').textContent=message;clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>$('#toast').textContent='',4300)}
async function api(path,data){
  const res=await fetch('/api/'+path,{method:data===undefined?'GET':'POST',credentials:'same-origin',headers:data===undefined?{}:{'Content-Type':'application/json'},body:data===undefined?undefined:JSON.stringify(data)});
  let obj={};try{obj=await res.json()}catch{throw Error('The server returned an unreadable response.')}
  if(!res.ok){if(res.status===401 && state){state=null;clearInterval(timer);renderAuth()}throw Object.assign(Error(obj.error || obj.detail || 'The request could not be completed.'),{status:res.status})}return obj;
}
const act=(action,data={})=>api('action',{action,...data});
async function reload(renderAfter=true){state=await api('state');if(renderAfter)render()}
function btn(label,op,attrs='',cls='btn'){return '<button type="button" class="'+cls+'" data-op="'+op+'" '+attrs+'>'+esc(label)+'</button>'}
function link(label,path,cls='btn'){return '<a class="'+cls+'" href="#'+esc(path)+'">'+esc(label)+'</a>'}
const opt=(value,label,selected)=>'<option value="'+esc(value)+'" '+(same(value,selected)?'selected':'')+'>'+esc(label)+'</option>';
function select(id,label,values,selected='',all=null){return '<label class="field">'+esc(label)+'<select id="'+esc(id)+'" name="'+esc(id)+'">'+(all===null?'':opt('',all,selected))+values.map(v=>Array.isArray(v)?opt(v[0],v[1],selected):opt(v,v,selected)).join('')+'</select></label>'}
function field(id,label,value='',type='text',attrs=''){return '<label class="field">'+esc(label)+'<input id="'+id+'" name="'+id+'" type="'+type+'" value="'+esc(value)+'" '+attrs+'></label>'}
const empty = text => '<p class="empty">'+esc(text)+'</p>';
const heading=(title,desc='',side='')=>'<header class="heading"><div><h1>'+esc(title)+'</h1>'+(desc?'<p class="muted">'+esc(desc)+'</p>':'')+'</div>'+side+'</header>';
const row=(label,detail,end='')=>'<div class="row"><div><h3>'+esc(label)+'</h3><small>'+esc(detail)+'</small></div>'+end+'</div>';
const block=(title,body)=>'<section class="block"><h2>'+esc(title)+'</h2>'+body+'</section>';
const stats = entries => '<div class="summarygrid">'+entries.map(([value,name])=>'<div class="stat"><strong>'+esc(value)+'</strong><span>'+esc(name)+'</span></div>').join('')+'</div>';
const bar=(value,label)=>'<div class="bar" role="meter" aria-label="'+esc(label)+'" aria-valuemin="0" aria-valuemax="100" aria-valuenow="'+Number(value)+'"><i style="width:'+Math.min(100,Math.max(0,Number(value)||0))+'%"></i></div>';
const badge=text=>'<span class="pill">'+esc(text)+'</span>';
const brand='<span class="brandmark" aria-hidden="true">Σ</span><span>CMI Study Studio</span>';
function drawSurface(){
  const c=$('.surface canvas');if(!c)return;
  const w=c.parentNode.clientWidth,h=c.parentNode.clientHeight;if(!w||!h)return;
  const d=Math.min(devicePixelRatio||1,2);c.width=w*d;c.height=h*d;const ctx=c.getContext('2d');if(!ctx)return;ctx.scale(d,d);
  function point(x,y){const z=Math.sin(x*1.45+.35)*Math.cos(y*.95)*.75+.2*x*y;return [w*.50+(x*.76+y*.55)*w*.22,h*.50+(y*.49-x*.22-z*.60)*Math.min(h*.36,w*.19)]}
  ctx.lineWidth=.85;
  for(let axis=0;axis<2;axis++)for(let i=0;i<=27;i++){ctx.beginPath();ctx.strokeStyle=axis?'rgba(224,235,166,.52)':'rgba(168,208,162,.62)';for(let j=0;j<=90;j++){let a=-2+i*4/27,b=-2+j*4/90;const [x,y]=axis?point(a,b):point(b,a);if(j)ctx.lineTo(x,y);else ctx.moveTo(x,y)}ctx.stroke()}
}
function renderAuth(){
  const signing=authMode==='login';
  root.innerHTML='<main class="auth" id="main"><section class="authart"><div class="brand">'+brand+'</div><div class="surface" aria-hidden="true"><canvas></canvas></div><div><p class="eyebrow">M.Sc. Data Science</p><h1>Your preparation workspace.</h1></div></section><section class="authbox"><p class="eyebrow">CMI Study Studio</p><h2>'+(signing?'Welcome back':'Create your workspace')+'</h2><form id="auth-form" class="flow">'+field('email','Email address','','email','required autocomplete="email"')+field('password','Password','','password','required '+(signing?'autocomplete="current-password"':'minlength="12" autocomplete="new-password"'))+(!signing?'<p class="meta">Use at least 12 characters. Enter the invitation code shared with you.</p>'+field('invite','Invitation code','','text','autocomplete="off"'):'')+'<div id="form-error" role="alert"></div><button class="primary">'+(signing?'Sign in':'Create account')+'</button></form><div class="flex">'+(signing?'New here?':'Already registered?')+btn(signing?'Create an account':'Sign in','authmode')+'</div></section></main>';requestAnimationFrame(drawSurface)
}
function shell(name,body){
 const navlink=(name,i)=>'<a href="#'+routeKey(name)+'" '+(ROUTES[phasePath()[0]||'dashboard']===name?'aria-current="page"':'')+'>'+icon(i)+esc(name)+'</a>';
 const email=state.user.email;
 root.innerHTML='<div class="wrap"><aside class="sidebar" id="nav"><a class="brand" href="#dashboard">'+brand+'</a><nav class="nav" aria-label="Study navigation">'+NAV.slice(0,10).map(navlink).join('')+'</nav><div class="navbottom">'+navlink('Settings',10)+'<div class="userline"><span class="avatar">'+esc(email[0]?.toUpperCase())+'</span><span class="meta truncate">'+esc(email)+'</span></div></div></aside><button class="scrim" hidden aria-label="Close navigation" data-op="menu"></button><div class="stage"><header class="topbar"><div class="flex">'+btn('Menu','menu','aria-controls="nav" aria-expanded="false"','btn mobile-menu')+'<span>Workspace &nbsp;/&nbsp; '+esc(name)+'</span></div><span>'+esc(new Intl.DateTimeFormat('en-IN',{weekday:'short',month:'short',day:'numeric',timeZone:state.settings.timezone}).format(new Date()))+'</span></header><main id="main" class="frame">'+body+'</main></div></div>';requestAnimationFrame(drawSurface)
}
function byAnswer(list,key){const out=new Map();for(const r of list){const k=r[key]||'Unclassified';const a=out.get(k)||[0,0,0];a[2]++;if(r.correct!=null){a[1]++;a[0]+=Number(r.correct)}out.set(k,a)}return [...out]}
function days(){if(state.activity)return new Map(Object.entries(state.activity));const result=new Map();for(const e of state.events){if(e.kind==='heartbeat')continue;result.set(e.day,(result.get(e.day)||0)+1)}return result}
function streak(active){const today=dateKey();let current=0,longest=0,run=0,prev='';let end=active.has(today)?today:addDays(today,-1);while(active.has(end)){current++;end=addDays(end,-1)}for(const day of [...active.keys()].sort()){run=prev && addDays(prev,1)===day?run+1:1;longest=Math.max(longest,run);prev=day}return {current,longest}}
function heatmap(){
 const active=days(),today=dateKey(),year=today.slice(0,4),start=year+'-01-01',stop=year+'-12-31',week=addDays(today,-6),{current,longest}=streak(active);
 let cells='';for(let i=0;i<new Date(start+'T12:00:00Z').getUTCDay();i++)cells+='<i aria-hidden="true"></i>';
 for(let d=start;d<=stop;d=addDays(d,1)){const n=active.get(d)||0;cells+='<i class="cell" title="'+d+' · '+n+' activities" data-level="'+Math.min(n,4)+'"></i>'}
 const keys=[...active.keys()];return block('Study activity','<div class="flex spread"><p class="meta">'+esc(year)+' · '+keys.filter(d=>d.startsWith(year)).length+' active days</p><span>'+current+' day streak</span></div><div class="heatwrap" tabindex="0" aria-label="Study activity heatmap"><div class="heat">'+cells+'</div></div><p class="meta">'+keys.filter(d=>d>=week&&d<=today).length+' active days this week · '+keys.filter(d=>d.startsWith(today.slice(0,7))).length+' this month · Longest streak '+longest+' days</p><div class="pills">'+[7,30,60,100].map(n=>longest>=n?badge(n+'-day milestone'):'').join('')+'</div>')
}
function dashboard(){
 const rs=state.responses,graded=rs.filter(r=>r.correct!=null),success=graded.filter(r=>r.correct).length,done=state.topics.filter(t=>progress(t.id).mastered).length,started=state.topics.filter(t=>!progress(t.id).mastered&&(progress(t.id).levels?.length||rs.some(r=>same(t.id,r.topic)))).length,topic=findT(state.last_topic)||state.topics.find(t=>!progress(t.id).mastered)||state.topics[0],today=dateKey(),goal=state.settings.daily_questions??0;
 const todayRs=rs.filter(r=>r.day===today),active=days(),minutes=Math.round(total(Object.values(state.study_time||{}))/60),due=state.revisions.filter(r=>r.stage>=0&&r.due<=today),todayPlan=state.plan.filter(p=>p.day===today);
 const hero=topic?'<section class="hero"><div class="surface" aria-hidden="true"><canvas></canvas></div><div class="eyebrow">Your learning path</div><h2>'+esc(topic.title)+'</h2><p>'+esc(topic.subject)+'</p>'+link(state.last_topic?'Continue learning':'Start your first lesson','learn/'+eID(topic.id),'lightbtn')+'</section>':'';
 return heading('Study overview')+hero+stats([[percent(done,state.topics.length)+'%','Syllabus mastered'],[rs.length,'Questions attempted'],[graded.length?percent(success,graded.length)+'%':'—','Answer accuracy'],[streak(active).current,'Day streak']])+'<div class="cols"><div>'+block('Subject progress',subjects().map(s=>{let ts=state.topics.filter(t=>t.subject===s),n=ts.filter(t=>progress(t.id).mastered).length;return '<div class="row"><div style="width:100%"><div class="flex spread"><a href="#subjects/'+eID(s)+'">'+esc(s)+'</a><small>'+n+' / '+ts.length+'</small></div>'+bar(percent(n,ts.length),s)+'</div></div>'}).join(''))+'</div><div>'+block('Today’s goals',(state.settings.reminder&&!active.has(today)?'<p class="meta">Complete a lesson activity or check an answer to record today’s study.</p>':'')+row('Questions',todayRs.length+' of '+goal,link('Practice','practice'))+row('Revision',due.length+' due',link('Review','revision'))+row('Study time',Math.round(Number(state.study_time?.[today]||0)/60)+' min of '+Math.round((state.settings.hours||0)*60)+' min')+todayPlan.map(p=>row(p.label,p.done?'Completed':'Scheduled')).join(''))+'</div></div>'+heatmap()+block('Preparation details',row('Topic mastery',done+' completed · '+started+' in progress · '+(state.topics.length-done-started)+' to start')+row('Answer history',success+' correct · '+(graded.length-success)+' incorrect · '+(rs.length-graded.length)+' awaiting assessment')+row('Daily study time',Math.round(minutes/Math.max(1,active.size))+' minutes per active day'))+block('Recent activity',state.events.filter(e=>e.kind!=='heartbeat').slice().sort((a,b)=>b.ts-a.ts).slice(0,8).map(e=>row(e.label||e.kind,e.day)).join('')||empty('Finish a lesson activity or answer a question to start your study history.'))
}
const topicOptions=(s='')=>state.topics.filter(t=>!s||t.subject===s).map(t=>[t.id,t.title]);
const sourcePDF=q=>q.document_id?'<a target="_blank" rel="noopener" href="/api/doc/'+eID(q.document_id)+'#page='+Number(q.page||1)+'">Original PDF · p. '+esc(q.page||1)+'</a>':'';
const qMark=q=>q.source==='PYQ'?[q.year,q.section&&'Part '+q.section,q.number&&'Q'+q.number].filter(Boolean).join(' · '):q.origin||'Original practice';
const topicTitle=id=>findT(id)?.title||id||'Unclassified';
const topicStatus=t=>progress(t.id).mastered?'Mastered':(progress(t.id).levels?.length||0)+' / 3 lessons';
function topicList(ts){return ts.map(t=>row(t.title,(t.subtopics||[]).join(' · '),link(topicStatus(t),'learn/'+eID(t.id)))).join('')}
function learn(subjectMode=false){
 const [,id,l]=phasePath(),t=subjectMode?null:findT(id);
 if(t){
  const levels=t.levels||[],done=progress(t.id).levels||[];
  const idx=Math.max(0,Math.min(levels.length-1,l===undefined?Math.max(0,levels.findIndex((_,i)=>!done.includes(i))):Number(l)||0)), level=levels[idx]||{};
  return heading(t.title,t.subject,link('All topics','learn'))+'<div class="tabs" aria-label="Lesson level">'+levels.map((_,i)=>link((done.includes(i)?'✓ ':'')+['Beginner','Intermediate','Advanced'][i],'learn/'+eID(t.id)+'/'+i,i===idx?'primary':'btn')).join('')+'</div><section class="block flow"><p class="eyebrow">Level '+(idx+1)+' · '+esc(t.subtopics?.[Math.min(idx,t.subtopics.length-1)]||'')+'</p><h2>'+esc(level.title)+'</h2><p class="source">'+esc(level.body)+'</p><h3>Worked example</h3><p class="source">'+esc(level.example)+'</p><div class="note"><h3>Formula or rule</h3><p class="source">'+esc(level.formula)+'</p>'+btn('Save formula','concept','data-kind="formula" data-level="'+idx+'"')+'</div><h3>Common mistake</h3><p>'+esc(level.mistake)+'</p><div class="tools">'+btn(done.includes(idx)?'Lesson completed':'Mark lesson complete','lesson','data-level="'+idx+'" '+(done.includes(idx)?'disabled':''),'primary')+btn('Save concept','concept','data-kind="concept" data-level="'+idx+'"')+link('Ask the tutor','ai-tutor/'+eID(t.id))+'</div></section>'+block('Topic checkpoint','<p>Complete all three lessons and check a practice answer, then earn at least 80% on the topic assessment.</p><div class="tools">'+btn('Take assessment','test','data-id="'+esc(t.id)+'"','primary')+btn('Practice this topic','topicpractice','data-id="'+esc(t.id)+'"')+'</div>')+block('Learning path',row('Subtopics',(t.subtopics||[]).join(' · '))+row('Prerequisites',(t.prerequisites||[]).map(topicTitle).join(', ')||'Start here.'))
 }
 let chosen=subjectMode && subjects().includes(id)?id:null;
 return heading(subjectMode?(chosen||'Subjects'):'Learning path',subjectMode?'Explore the topics in the official syllabus.':'Build each topic from its first principles to an exam-style assessment.')+(chosen?link('All subjects','subjects'):'')+subjects().filter(s=>!chosen||s===chosen).map(s=>{const ts=state.topics.filter(t=>t.subject===s);return block(s,(subjectMode?'<p>'+esc(state.subject_guides?.[s]?.intro||'')+'</p><p class="meta">Prerequisites · '+esc((state.subject_guides?.[s]?.prerequisites||[]).join(' · '))+'</p>':'')+(subjectMode&&!chosen?row(ts.length+' topics',ts.slice(0,3).map(t=>t.title).join(' · '),link('Open subject','subjects/'+eID(s))):topicList(ts)))}).join('')
}
function filtered(source){
 const wrong=new Set(state.responses.filter(r=>r.correct===0||r.correct===false).map(r=>r.topic));
 return state.questions.filter(q=>q.source===source&&q.purpose!=='assessment'&&q.status!=='withdrawn'&&(!filters.subject||q.subject===filters.subject)&&(!filters.topic||q.topic===filters.topic)&&(!filters.difficulty||q.difficulty===filters.difficulty)&&(!filters.type||q.type===filters.type)&&(!filters.year||same(q.year,filters.year))&&(!filters.weak||wrong.has(q.topic)))
}
function sessionList(kinds){const ss=state.sessions.filter(s=>kinds.includes(s.kind));return ss.length?block('Saved sessions',ss.slice(0,14).map(s=>row(s.title,s.ids.length+' questions · '+(s.status==='active'?'In progress':'Submitted'),link(s.status==='active'?'Resume':'View report','session/'+eID(s.id)))).join('')):''}
function filterForm(source,mode){
 const pool=state.questions.filter(q=>q.source===source),isPYQ=source==='PYQ';
 return '<div class="gridform">'+select('filter-subject','Subject',unique(pool.map(q=>q.subject)).sort(),filters.subject,'All subjects')+select('filter-topic','Topic',topicOptions(filters.subject),filters.topic,'All topics')+select('filter-difficulty','Difficulty',unique(pool.map(q=>q.difficulty)).sort(),filters.difficulty,'All difficulties')+select('filter-type','Question format',unique(pool.map(q=>q.type)).sort(),filters.type,'All formats')+(isPYQ?select('filter-year','Examination year',unique(pool.map(q=>q.year)).sort((a,b)=>b-a),filters.year,'All years'):'')+'</div>'+(mode==='practice'?'<label><input type="checkbox" id="filter-weak" '+(filters.weak?'checked':'')+'> Prioritize topics with previous mistakes</label>':'')
}
function practice(mode){
 const isPYQ=mode==='pyqs',isMock=mode==='mock-tests',source=isPYQ?'PYQ':'Practice',qs=filtered(source);
 const intro=isPYQ?'Browse original questions and open the cited paper page.':isMock?'Configure a timed test or attempt a complete previous paper.':'Choose a topic, or mix questions across the syllabus.';
 let controls=filterForm(source,mode)+'<div class="gridform">'+field('nq','Number of questions',Math.max(1,Math.min(qs.length,isMock?40:5)),'number','min="1" max="160"')+(isMock?field('duration','Duration in minutes',180,'number','min="1" max="720"'):'')+'</div><div class="tools">'+btn(isMock?'Start timed mock':'Start practice','startfilter','data-mode="'+mode+'" '+(!qs.length?'disabled':''),'primary')+'<span class="meta">'+qs.length+' matching questions</span></div>';
 let years=unique(state.questions.filter(q=>q.source==='PYQ').map(q=>q.year)).sort((a,b)=>b-a);
 const paperDoc=state.documents.find(d=>d.kind==='paper'&&same(d.year,years[0]));let paperBlock=(isMock||isPYQ)?block('Year-wise papers','<div class="gridform">'+select('paper-year','Complete paper',years,years[0])+field('paper-min','Practice timer in minutes',paperDoc?.duration||'', 'number','min="1" max="720" placeholder="Optional"')+'</div><p id="paper-info" class="meta">'+esc(paperInfo(paperDoc))+'</p>'+btn('Attempt original paper','paper','', 'primary')):'';
 let index='';
 if(isPYQ){
  let pg=Math.min(questionPage,Math.max(0,Math.ceil(qs.length/16)-1));index=block('Question index',(qs.slice(pg*16,pg*16+16).map(q=>row(qMark(q),String(q.prompt).slice(0,160),btn('Open','inspect','data-id="'+esc(q.id)+'"'))).join('')||empty('No questions match these filters.'))+'<div class="tools">'+btn('Previous','qpage','data-n="'+(pg-1)+'" '+(pg===0?'disabled':''))+'<small>Page '+(pg+1)+' of '+Math.max(1,Math.ceil(qs.length/16))+'</small>'+btn('Next','qpage','data-n="'+(pg+1)+'" '+((pg+1)*16>=qs.length?'disabled':''))+'</div>');
 }
 return heading(ROUTES[mode],intro)+paperBlock+block(isMock?'Custom mock':isPYQ?'Topic and subject practice':'Custom practice',controls)+index+(isPYQ?pyqAnalysis():'')+sessionList(isMock?['mock','paper','test']:isPYQ?['paper']:['practice']);
}
function pyqAnalysis(){const qs=state.questions.filter(q=>q.source==='PYQ'), frequency=key=>{let m={};qs.forEach(q=>{const k=key(q);m[k]=(m[k]||0)+1});return Object.entries(m).sort((a,b)=>b[1]-a[1])};return '<details class="block"><summary>Past-paper distributions</summary><p class="meta">Counts use the current classifications. Related questions can assess several concepts.</p><h3>Recurring topics</h3>'+frequency(q=>topicTitle(q.topic)).map(([k,v])=>row(k,v+' questions')).join('')+'<h3>Year and subject</h3>'+frequency(q=>q.year+' · '+(q.subject||'Unclassified')).map(([k,v])=>row(k,v+' questions')).join('')+'<h3>Year and difficulty</h3>'+frequency(q=>q.year+' · '+(q.difficulty||'Unclassified')).map(([k,v])=>row(k,v+' questions')).join('')+'</details>'}
const answered = a => a!=null && (Array.isArray(a)?a.length>0:String(a).trim()!=='');
const strAnswer=a=>a==null?'':Array.isArray(a)?a.join(', '):typeof a==='object'?Object.entries(a).map(([k,v])=>k+' → '+v).join(', '):String(a);
function questionMeta(q){return '<div class="pills">'+badge(qMark(q))+'<span class="meta">'+esc([q.difficulty,q.type,q.minutes&&q.minutes+' min',q.marks&&q.marks+' marks'].filter(Boolean).join(' · '))+'</span></div>'}
function questionText(q){
 const context=q.context||q.shared_context||q.preamble||'';
 return questionMeta(q)+(context?'<p class="source">'+esc(context)+'</p>':'')+'<p class="source '+(/program|code|graph|table/i.test(q.type)?'mono':'')+'">'+esc(q.prompt)+'</p>'+(q.source==='PYQ'?'<p class="meta">'+sourcePDF(q)+'</p>':'');
}
function responseInput(q,current,disabled=false){
 const options=q.options||[], multi=/multi.*select|multiple[- ]response|select all/i.test(q.type)||q.multiple===true||q.source==='PYQ'&&same(String(q.section).replace(/part\s*/i,''),'A')&&Number(q.year)>=2021;
 if(options.length){
  return '<fieldset class="options" '+(disabled?'disabled':'')+'><legend>'+ (multi?'Select all correct options':'Select one answer')+'</legend>'+options.map((o,i)=>{const value=typeof o==='string'?o:o.value??o.label??o.text,label=typeof o==='string'?o:o.text||o.label;return '<label class="option"><input name="response" type="'+(multi?'checkbox':'radio')+'" value="'+esc(value)+'" '+((Array.isArray(current)?current:[current]).some(v=>same(v,value))?'checked':'')+'><span>'+esc(label)+'</span></label>'}).join('')+'</fieldset>'
 }
 return '<label class="field">Your answer'+(/match/i.test(q.type)?' <small>Enter the pairs in the format requested by the question.</small>':'')+'<textarea id="response-text" '+(disabled?'disabled':'')+'>'+esc(strAnswer(current))+'</textarea></label>';
}
function readAnswer(){const items=$$('input[name="response"]');if(items.length){const picked=items.filter(o=>o.checked).map(o=>o.value);return items[0].type==='checkbox'?picked:picked[0]||''}return val('response-text')}
function formatFeedback(f){
 if(!f)return '';
 const title=f.status==='withdrawn'?'Withdrawn question':f.correct===true?'Correct':f.correct===false?'Incorrect':'Compare your reasoning';
 const reference=f.solution_url && /^https?:\/\//i.test(f.solution_url)?'<p><a target="_blank" rel="noopener" href="'+esc(f.solution_url)+'">Official solution reference</a></p>':'';
 return '<div class="feedback flow"><h3>'+title+'</h3>'+(f.answer!=null?'<p><strong>Answer</strong> '+esc(strAnswer(f.answer))+'</p>':'')+'<p class="source">'+esc(f.solution||'A verified solution is pending for this question.')+'</p>'+reference+(f.rubric?.length?'<ul>'+[].concat(f.rubric).map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul>':'')+(f.option_feedback&&Object.keys(f.option_feedback).length?'<details><summary>Reasoning for each option</summary>'+Object.entries(f.option_feedback).map(([k,v])=>'<p><strong>'+esc(k)+'</strong> '+esc(v)+'</p>').join('')+'</details>':'')+(f.concept?'<p><strong>Related concept</strong> '+esc(f.concept)+'</p>':'')+'</div>'
}
const savedFeedback=new Map();
function sessionView(s){
 if(!s)return heading('Study session')+empty('This session is unavailable.');
 if(s.status!=='active')return report(s);
 const i=s.index||0,q=findQ(s.ids[i]);if(!q)return empty('This question is unavailable in your library.');
 const cached=s.checked?.[q.id]||savedFeedback.get(s.id+'|'+q.id),review=s.flags.includes(q.id);
 return heading(s.title,(s.kind==='practice'?'Practice':'Exam')+' · '+s.ids.length+' questions',s.deadline?'<span class="timer" id="timer" role="timer"></span>':'')+'<section class="question flow"><div class="flex spread"><strong>Question '+(i+1)+' of '+s.ids.length+'</strong><span id="save-status" class="meta" aria-live="polite"></span></div>'+questionText(q)+responseInput(q,s.answers[q.id],!!cached)+'<div class="tools">'+(s.kind==='practice'?btn('Check answer','check',cached?'disabled':'','primary')+btn('Hint','hint'):'')+btn(review?'Unmark review':'Mark for review','flag')+btn('Clear response','clear',cached?'disabled':'')+btn(state.bookmarks.includes(q.id)?'Remove bookmark':'Bookmark','bookmark','data-id="'+esc(q.id)+'"')+'</div><div id="hint-area"></div>'+formatFeedback(cached)+'<div class="tools">'+btn('Previous','jump','data-index="'+(i-1)+'" '+(i===0?'disabled':''))+btn('Next','jump','data-index="'+(i+1)+'" '+(i===s.ids.length-1?'disabled':''))+btn('Submit session','finish','','primary')+'</div></section>'+block('Question navigation','<div class="pager">'+s.ids.map((id,j)=>'<button data-op="jump" data-index="'+j+'" class="'+(answered(s.answers[id])?'answered ':'')+(s.flags.includes(id)?'flagged ':'')+(i===j?'active':'')+'" aria-label="Question '+(j+1)+(s.flags.includes(id)?', marked for review':'')+'">'+(j+1)+'</button>').join('')+'</div>')
}
function report(s){
 const r=s.report||{};
 const grouping=(group,isTopic=false)=>Object.entries(group||{}).map(([label,x])=>row(isTopic?topicTitle(label):label,x.correct+' correct · '+x.incorrect+' incorrect · '+x.pending+' pending · '+x.unattempted+' unattempted')).join('');
 return heading(s.title,'Completed session report',link('Study overview','dashboard'))+stats([[r.score+' / '+r.max_score,r.provisional?'Provisional score':'Score'],[r.accuracy==null?'—':r.accuracy+'%','Graded accuracy'],[Math.ceil((r.seconds||0)/60)+' min','Elapsed time'],[r.unattempted,'Unattempted']])+block('Performance',row('Scoring',r.score_basis||'Practice scoring units')+row('Answers',r.correct+' correct · '+r.incorrect+' incorrect · '+r.pending+' awaiting assessment')+grouping(r.by_subject)+'<details><summary>Topic breakdown</summary>'+grouping(r.by_topic,true)+'</details>')+block('Solutions and review',s.ids.map((id,i)=>{const q=findQ(id),f=r.feedback?.[id],manual=f?.correct==null&&answered(s.answers[id])&&f?.status!=='withdrawn';return '<details><summary>Question '+(i+1)+' · '+esc(!answered(s.answers[id])?'Unattempted':f?.correct===true?'Correct':f?.correct===false?'Incorrect':'Awaiting assessment')+'</summary>'+(q?questionText(q):'')+'<p><strong>Your answer</strong> '+esc(strAnswer(s.answers[id])||'Unattempted')+'</p>'+formatFeedback(f)+(manual?'<div class="tools">'+btn('My answer meets the rubric','grade','data-id="'+esc(id)+'" data-yes="1"')+btn('Needs revision','grade','data-id="'+esc(id)+'" data-yes="0"')+'</div>':'')+btn('Save for revision','saveq','data-id="'+esc(id)+'"')+'</details>'}).join(''))
}
function revision(){
 const active=state.revisions.filter(r=>r.stage>=0),due=active.filter(r=>r.due<=state.today);
 const rRow=r=>'<article class="row"><div><h3>'+esc(r.label)+'</h3><small>'+esc([topicTitle(r.topic),r.kind,'Due '+r.due].join(' · '))+'</small></div><div class="tools">'+(r.qid?btn('Practice','one','data-id="'+esc(r.qid)+'"'):r.topic?link('Read lesson','learn/'+eID(r.topic)):'')+(r.due<=state.today?btn('Reviewed','revised','data-id="'+esc(r.id)+'"','primary'):'')+'</div></article>';
 return heading('Revision','Revisit errors, bookmarked questions and saved formulas.')+stats([[due.length,'Due now'],[active.length-due.length,'Scheduled'],[state.bookmarks.length,'Bookmarks'],[state.revisions.length-active.length,'Completed cycles']])+block('Due for review',due.map(rRow).join('')||empty('Your due review list is clear.'))+block('Upcoming reviews',active.filter(r=>r.due>state.today).map(rRow).join('')||empty('Save a formula or bookmark a question to schedule a review.'))+block('Bookmarked questions',state.bookmarks.map(id=>{const q=findQ(id);return q?row(qMark(q),q.prompt,btn('Practice','one','data-id="'+esc(id)+'"')):''}).join('')||empty('Your bookmarked questions will appear here.'))
}
function planForm(p={}){
 return '<form class="plan-form flow" data-id="'+esc(p.id||'')+'"><div class="gridform">'+field('day','Date',p.day||state.today,'date','required')+select('topic','Topic',topicOptions(),p.topic||'','General study')+'</div>'+field('label','Study task',p.label||'','text','maxlength="160" required')+'<button class="primary">'+(p.id?'Save changes':'Add task')+'</button></form>'
}
function planner(){
 return heading('Study planner','Schedule lessons, practice and revision through your exam date.',link('Edit study goals','settings'))+block('Plan ahead',row('Syllabus deadline',state.settings.target_date)+row('Exam date',state.settings.exam_date)+row('Weekly study target',state.settings.weekly_hours+' hours')+'<div class="tools">'+btn(state.plan.length?'Recalculate schedule':'Generate schedule','generateplan','','primary')+'</div>')+block('Study schedule',state.plan.length?state.plan.map(p=>'<article><div class="row"><div><small>'+esc(p.day)+'</small><h3>'+esc(p.label)+'</h3><small>'+esc(p.topic?topicTitle(p.topic):'General study')+'</small></div>'+btn(p.done?'Reopen':'Mark done','plandone','data-id="'+esc(p.id)+'"')+'</div><details><summary>Edit task</summary>'+planForm(p)+'</details></article>').join(''):empty('Generate a plan from your remaining topics or add a task below.'))+block('Add a study task',planForm())
}
function analytics(){
 const rs=state.responses,graded=rs.filter(r=>r.correct!=null),groups=(key,topic=false)=>byAnswer(rs,key).sort((a,b)=>percent(b[1][0],b[1][1])-percent(a[1][0],a[1][1])).map(([g,[c,n,all]])=>'<div class="row"><div style="width:100%"><div class="flex spread"><strong>'+esc(topic?topicTitle(g):g)+'</strong><small>'+c+' / '+n+' graded · '+(n?percent(c,n)+'%':'—')+'</small></div>'+bar(percent(c,n),g)+'</div></div>').join('');
 const weak=byAnswer(rs,'topic').filter(([,a])=>a[1]>a[0]).sort((a,b)=>(b[1][1]-b[1][0])-(a[1][1]-a[1][0]));
 const period = unit=>{const ranges=new Map();for(const r of rs){const day=unit==='month'?r.day.slice(0,7):addDays(r.day,-((new Date(r.day+'T12:00:00Z').getUTCDay()+6)%7));const a=ranges.get(day)||[0,0];if(r.correct!=null){a[1]++;a[0]+=Number(r.correct)}ranges.set(day,a)}return [...ranges].sort((a,b)=>b[0].localeCompare(a[0])).slice(0,12).map(([day,[c,n]])=>row(day,c+' / '+n+' correct among graded answers')).join('')};
 const subjectRank=byAnswer(rs,'subject').filter(([,a])=>a[1]).sort((a,b)=>b[1][0]/b[1][1]-a[1][0]/a[1][1]);
 return heading('Performance analytics','Your results update after each checked answer and submitted assessment.')+stats([[rs.length,'Attempts'],[graded.length?percent(graded.filter(r=>r.correct).length,graded.length)+'%':'—','Graded accuracy'],[rs.length?Math.round(total(rs.map(r=>r.seconds))/rs.length)+'s':'—','Average time per question'],[state.sessions.filter(s=>s.kind==='mock'&&s.status==='submitted').length,'Completed mocks']])+(rs.length?'<div class="cols"><div>'+block('Subject accuracy',groups('subject'))+block('Topic accuracy',groups('topic',true))+'</div><div>'+block('Difficulty accuracy',groups('difficulty'))+block('Question-format accuracy',groups('type'))+'</div></div>'+block('Focus for your next session',(subjectRank.length?row('Strongest subject',subjectRank[0][0])+row('Lowest accuracy',subjectRank.at(-1)[0]):'')+(weak.slice(0,4).map(([t,a])=>row(topicTitle(t),a[1]-a[0]+' incorrect attempts',findT(t)?btn('Practice','topicpractice','data-id="'+esc(t)+'"'):'' )).join('')||empty('No graded mistakes yet.')))+block('Weekly performance',period('week'))+block('Monthly performance',period('month')):block('Your first result',empty('Complete a practice question to see your accuracy and recommendations.')+link('Open practice','practice')))+block('Exam scores',state.sessions.filter(s=>s.kind!=='practice'&&s.status==='submitted').map(s=>row(s.title,s.report.score+' / '+s.report.max_score,link('Report','session/'+eID(s.id)))).join('')||empty('Submitted exams will appear here.'))
}
function tutor(){
 let id=phasePath()[1]||'',qid=phasePath()[2]||'',q=findQ(qid);
 return heading('AI tutor','Use your course materials to get a hint, work through a concept or build a quiz.')+block('Study conversation','<form id="tutor-form" class="flow"><div class="gridform">'+select('t-topic','Syllabus topic',topicOptions(),id,'Find from question')+select('t-mode','Tutor activity',[['hint','First hint'],['explain','Step-by-step explanation'],['quiz','Curated quiz'],['generate','Generate original questions']],tutorMode)+'</div>'+(q?'<p>'+esc(qMark(q))+' · '+esc(q.prompt)+'</p>':'')+'<label class="field">Your question<textarea id="t-query" maxlength="2000" placeholder="Where should I start with this problem?">'+esc(tutorText)+'</textarea></label><button class="primary">Ask tutor</button><div id="tutor-status" role="status"></div></form>')+(tutorResult?block('Tutor response','<p class="source">'+esc(tutorResult.text)+'</p>'+(tutorResult.sources?.length?'<h3>Sources</h3>'+tutorResult.sources.map(s=>'<p class="meta">'+esc(s.name)+(s.page?' · p. '+esc(s.page):'')+'</p>').join(''):'')+(tutorResult.ids?.length?btn('Start this quiz','tutorquiz','','primary'):'')):'')
}
function settings(){
 const c=state.settings;
 return heading('Settings','Manage your study preferences and private source library.',btn('Sign out','logout'))+block('Study preferences','<form id="settings-form" class="flow"><div class="gridform">'+field('exam_date','Exam date',c.exam_date,'date','required')+field('target_date','Syllabus deadline',c.target_date,'date','required')+field('hours','Available hours per study day',c.hours,'number','min=".25" max="16" step=".25" required')+field('weekly_hours','Hours per week',c.weekly_hours,'number','min="1" max="112" step=".25" required')+field('daily_questions','Daily question target',c.daily_questions,'number','min="1" max="500" required')+field('daily_topics','Daily topic target',c.daily_topics||1,'number','min="1" max="20" required')+field('timezone','Study timezone',c.timezone,'text','required')+select('theme','Appearance',['system','light','dark'],c.theme)+field('intervals','Revision intervals in days',c.intervals.join(', '),'text','required')+'</div><label><input type="checkbox" id="reminder" '+(c.reminder?'checked':'')+'> Show a daily streak reminder on the dashboard</label><div><button class="primary">Save preferences</button></div></form>')+block('Source library',state.documents.map(d=>row(d.name,[d.kind,d.year,d.pages&&d.pages+' pages'].filter(Boolean).join(' · '),'<a class="btn" href="/api/doc/'+eID(d.id)+'" target="_blank" rel="noopener">Open PDF</a>')).join('')||empty('Upload an official syllabus, paper, or reference PDF below.'))+
 (state.user.admin?block('Import document','<form id="upload-form" class="flow"><div class="gridform">'+select('doc-kind','Document type',[['material','Reference material'],['syllabus','Syllabus'],['paper','Past paper']])+field('doc-year','Exam year for a paper','','number','min="1900" max="2100"')+'</div><label class="field">PDF file (up to 16 MB)<input type="file" id="doc-file" accept="application/pdf,.pdf" required></label><button class="primary">Upload and extract</button><span id="upload-status" role="status"></span></form>')+block('Review extracted questions','<p>Open a past question to check its text, classification and original page.</p>'+link('Browse previous questions','pyqs')):'')
}
function inspect(q){
 if(!q)return empty('Question unavailable.');
 const canEdit=state.user.admin && q.source==='PYQ';
 return heading(qMark(q),topicTitle(q.topic),link('Question index','pyqs'))+block('Question',questionText(q)+(q.options||[]).map(o=>'<p>'+esc(typeof o==='string'?o:o.text||o.label)+'</p>').join('')+'<div class="tools">'+btn('Attempt question','one','data-id="'+esc(q.id)+'"','primary')+btn(state.bookmarks.includes(q.id)?'Remove bookmark':'Bookmark','bookmark','data-id="'+esc(q.id)+'"')+link('Ask tutor','ai-tutor/'+eID(q.topic||'')+'/'+eID(q.id))+'</div>')+(canEdit?'<details class="block"><summary>Correct extraction</summary><form id="edit-question" class="flow"><label class="field">Extracted wording<textarea id="edit-prompt" required>'+esc(q.prompt)+'</textarea></label><div class="gridform">'+select('edit-topic','Topic classification',topicOptions(),q.topic||'','Unclassified')+field('edit-sub','Subtopic',q.subtopic||'')+select('edit-diff','Difficulty',['Easy','Medium','Hard'],q.difficulty||'','Unclassified')+field('edit-page','Source page',q.page,'number','min="1" required')+field('edit-type','Question format',q.type)+field('edit-marks','Marks',q.marks??'','number','min="0" step="any"')+field('edit-minutes','Estimated minutes',q.minutes??'','number','min="0" step="any"')+'</div><label class="field">Replacement options, one per line<textarea id="edit-opts"></textarea></label>'+field('edit-key','Replacement answer or JSON answer set')+'<label class="field">Replacement verified solution<textarea id="edit-sol"></textarea></label><button class="primary">Save correction</button></form></details>':'')
}
function render(){
 clearInterval(timer);timer=null;runView=null;
 if(!state)return renderAuth();
 document.documentElement.dataset.theme=state.settings.theme==='system'?(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'):state.settings.theme;
 const [page='dashboard',id]=phasePath();let body,name=ROUTES[page]||'Dashboard';
 switch(page){case 'learn':body=learn();break;case 'subjects':body=learn(true);break;case 'practice':case 'pyqs':case 'mock-tests':body=practice(page);break;case 'revision':body=revision();break;case 'analytics':body=analytics();break;case 'study-planner':body=planner();break;case 'ai-tutor':body=tutor();break;case 'settings':body=settings();break;case 'session':runView=state.sessions.find(s=>same(s.id,id));body=sessionView(runView);name='Study session';break;case 'question':body=inspect(findQ(id));name='Question library';break;default:body=dashboard()}
 document.title=name+' · CMI Study Studio';shell(name,body);if(runView?.deadline&&runView.status==='active'){updateTimer();timer=setInterval(updateTimer,500)}
}
function updateSession(s){const i=state.sessions.findIndex(x=>same(x.id,s.id));if(i<0)state.sessions.unshift(s);else state.sessions[i]=s;if(runView&&same(runView.id,s.id))runView=s}
function setStatus(text){const el=$('#save-status');if(el)el.textContent=text}
function flush(){
 clearTimeout(saveLater);saveLater=null;if(!pendingDraft)return timeSaving;
 const draft=pendingDraft;pendingDraft=null;
 timeSaving=timeSaving.catch(()=>{}).then(async()=>{const res=await act('save',draft);updateSession(res.session);setStatus('Saved');if(res.session.status!=='active'&&phasePath()[0]==='session')render()}).catch(err=>{if(!pendingDraft)pendingDraft=draft;setStatus('Save failed');notify(err.message);throw err});return timeSaving;
}
function draftAnswer(){if(!runView||runView.status!=='active')return;pendingDraft={sid:runView.id,qid:runView.ids[runView.index],answer:readAnswer()};setStatus('Saving…');clearTimeout(saveLater);saveLater=setTimeout(()=>flush().catch(()=>{}),320)}
async function updateTimer(){const el=$('#timer');if(!el||!runView)return;const secs=Math.max(0,runView.deadline-Math.floor(Date.now()/1000));el.textContent=Math.floor(secs/60)+':'+String(secs%60).padStart(2,'0');if(!secs&&!routeChanging){routeChanging=true;try{await flush();await act('submit',{sid:runView.id});await reload();notify('Time elapsed. Your exam was submitted.')}catch(err){notify(err.message)}finally{routeChanging=false}}}
async function begin(kind,ids,title,minutes=null,topic=null){if(!ids.length)throw Error('Choose at least one matching question.');const {session}=await act('start',{kind,ids,title,minutes,topic});updateSession(session);go('session/'+eID(session.id))}
function shuffle(items){const arr=[...items];for(let i=arr.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[arr[i],arr[j]]=[arr[j],arr[i]]}return arr}
function testPool(id){const items=state.questions.filter(q=>q.topic===id&&q.source==='Practice'&&!q.origin), assessment=items.filter(q=>q.purpose==='assessment');return assessment.length>=3?assessment:items}
function requiredNumber(id,lo,hi){const n=Number(val(id));if(!Number.isInteger(n)||n<lo||n>hi)throw Error('Enter a whole number between '+lo+' and '+hi+'.');return n}
async function changeAndRender(action,data,msg){await act(action,data);await reload();if(msg)notify(msg)}
async function clickOp(op,el){
 const data=el.dataset,[page,id]=phasePath(),s=runView,q=s?findQ(s.ids[s.index]):null,t=findT(id);
 if(op==='authmode'){authMode=authMode==='login'?'register':'login';renderAuth();return}
 if(op==='menu'){const wrap=$('.wrap'),open=wrap.classList.toggle('open');$('.scrim').hidden=!open;$('.mobile-menu').setAttribute('aria-expanded',open);return}
 if(op==='logout'){await api('logout',{});state=null;savedFeedback.clear();tutorResult=null;tutorText='';location.hash='';renderAuth();return}
 if(op==='lesson')return changeAndRender('lesson',{topic:id,level:Number(data.level)},'Learning activity recorded.');
 if(op==='concept'){const lv=t.levels[Number(data.level)];return changeAndRender('revise_save',{topic:id,label:data.kind==='formula'?lv.formula:lv.title,kind:data.kind},'Added to your revision schedule.')}
 if(op==='test')return begin('test',testPool(data.id).map(x=>x.id),topicTitle(data.id)+' assessment',null,data.id);
 if(op==='topicpractice'){filters={subject:'',topic:data.id,difficulty:'',type:'',year:'',weak:false};go('practice');return}
 if(op==='startfilter'){const mode=data.mode,pool=filtered(mode==='pyqs'?'PYQ':'Practice'),cnt=requiredNumber('nq',1,160);if(cnt>pool.length)throw Error('The filters match only '+pool.length+' questions. Reduce the number or broaden the filters.');return begin(mode==='mock-tests'?'mock':'practice',shuffle(pool).slice(0,cnt).map(o=>o.id),(filters.topic?topicTitle(filters.topic):filters.subject||'Mixed')+(mode==='mock-tests'?' mock':' practice'),mode==='mock-tests'?requiredNumber('duration',1,720):null)}
 if(op==='paper'){const year=val('paper-year'),ids=state.questions.filter(x=>x.source==='PYQ'&&same(x.year,year)).map(x=>x.id);return begin('paper',ids,year+' CMI entrance paper',val('paper-min')?requiredNumber('paper-min',1,720):null)}
 if(op==='qpage'){questionPage=Math.max(0,Number(data.n));render();$('#filter-year')?.focus();return}
 if(op==='inspect'){go('question/'+eID(data.id));return}
 if(op==='one')return begin('practice',[data.id],qMark(findQ(data.id))+' practice');
 if(op==='bookmark'){const result=await act('bookmark',{qid:data.id});await reload();notify(result.bookmarked?'Bookmarked.':'Bookmark removed.');return}
 if(op==='saveq')return changeAndRender('revise_save',{qid:data.id,kind:'question'},'Added to revision.');
 if(op==='revised')return changeAndRender('revise_done',{id:data.id},'Review completed.');
 if(op==='generateplan')return changeAndRender('generate_plan',{},'Your schedule is ready.');
 if(op==='plandone'){const p=state.plan.find(x=>same(x.id,data.id));return changeAndRender('plan_edit',{id:p.id,done:!p.done})}
 if(op==='tutorquiz')return begin('practice',tutorResult.ids,'Tutor quiz');
 if(op==='hint'){const rs=await act('tutor',{qid:q.id,topic:q.topic,mode:'hint',question:'Give me a first hint.'});$('#hint-area').innerHTML='<div class="note">'+esc(rs.text)+'</div>';return}
 if(op==='grade'){await act('review_grade',{sid:s.id,qid:data.id,correct:data.yes==='1'});await reload();return}
 if(!s)return;
 if(op==='check'){const answer=readAnswer();await flush();const r=await act('answer',{sid:s.id,qid:q.id,answer});if(r.feedback)savedFeedback.set(s.id+'|'+q.id,r.feedback);await reload();return}
 if(op==='finish'){
  if(!confirm('Submit this session and open your results?'))return;
  await flush();await act('submit',{sid:s.id});await reload();return
 }
 if(['jump','flag','clear'].includes(op)){
  await flush();const params={sid:s.id,qid:q.id};
  if(op==='jump')params.index=Number(data.index);if(op==='flag')params.flag=!s.flags.includes(q.id);if(op==='clear')params.answer='';
  const r=await act('save',params);updateSession(r.session);render();return
 }
}
function readFile(file){return new Promise((resolve,reject)=>{const rdr=new FileReader();rdr.onerror=()=>reject(Error('This PDF could not be read.'));rdr.onload=()=>resolve(String(rdr.result).split(',')[1]);rdr.readAsDataURL(file)})}
async function submitForm(f){
 if(f.id==='auth-form'){await api(authMode,{email:val('email'),password:val('password'),invite:val('invite'),timezone:Intl.DateTimeFormat().resolvedOptions().timeZone});await reload();return}
 if(f.id==='settings-form'){const values=Object.fromEntries(new FormData(f));values.intervals=val('intervals').split(',').map(v=>Number(v.trim()));values.reminder=$('#reminder').checked;return changeAndRender('settings',{values},'Preferences saved.')}
 if(f.id==='upload-form'){
  const file=$('#doc-file').files[0];if(!file||file.size>16*1024*1024)throw Error('Choose a PDF of up to 16 MB.');const kind=val('doc-kind');if(kind==='paper'&&!val('doc-year'))throw Error('Enter the examination year printed on the paper.');
  $('#upload-status').textContent=' Importing PDF…';await api('upload',{name:file.name,kind,year:val('doc-year')?Number(val('doc-year')):null,base64:await readFile(file)});await reload();notify('Document imported.');return
 }
 if(f.id==='edit-question'){
  const changes={prompt:val('edit-prompt'),topic:val('edit-topic')||'unclassified',difficulty:val('edit-diff')||'Unclassified',page:Number(val('edit-page'))};
  if(val('edit-sub'))changes.subtopic=val('edit-sub');
  for(const [key,input] of [['type','edit-type'],['solution','edit-sol']])if(val(input))changes[key]=val(input);
  for(const [key,input] of [['marks','edit-marks'],['minutes','edit-minutes']])if(val(input))changes[key]=Number(val(input));
  if(val('edit-key')){try{changes.answer=JSON.parse(val('edit-key'))}catch{changes.answer=val('edit-key')}}
  if(val('edit-opts'))changes.options=val('edit-opts').split('\n').map(v=>v.trim()).filter(Boolean);
  return changeAndRender('admin_edit',{qid:phasePath()[1],changes},'Source correction saved.')
 }
 if(f.classList.contains('plan-form')){const a=Object.fromEntries(new FormData(f));a.id=f.dataset.id||null;a.topic=a.topic||null;return changeAndRender('plan_edit',a,'Task saved.')}
 if(f.id==='tutor-form'){
  tutorText=val('t-query');tutorMode=val('t-mode');const topic=val('t-topic');$('#tutor-status').textContent='Consulting your study library…';const result=await act('tutor',{mode:tutorMode,topic,qid:phasePath()[2]||null,question:tutorText});tutorResult=result;await reload(false);
  if(phasePath()[0]==='ai-tutor'){history.replaceState(null,'','#ai-tutor/'+eID(topic)+(phasePath()[2]?'/'+eID(phasePath()[2]):''));render()}return
 }
}
document.addEventListener('submit',async e=>{e.preventDefault();const form=e.target,button=e.submitter||$('button[type=submit]',form);if(button?.disabled)return;if(button)button.disabled=true;
 try{await submitForm(form)}catch(err){if($('#form-error')){$('#form-error').className='error';$('#form-error').textContent=err.message}else notify(err.message);for(const id of ['upload-status','tutor-status'])if(document.getElementById(id))document.getElementById(id).textContent=''}finally{if(button)button.disabled=false}
});
document.addEventListener('click',async e=>{
 const el=e.target.closest('[data-op]');if(!el)return;
 if(el.disabled)return;const op=el.dataset.op;el.disabled=true;try{await clickOp(op,el)}catch(err){notify(err.message)}finally{el.disabled=false}
});
document.addEventListener('input',e=>{if(e.target.id==='response-text')draftAnswer()});
document.addEventListener('change',e=>{
 const el=e.target;
 if(el.name==='response'){draftAnswer();return}
 if(el.id==='paper-year'){const d=state.documents.find(x=>x.kind==='paper'&&same(x.year,el.value));if($('#paper-min'))$('#paper-min').value=d?.duration||'';const info=$('#paper-info');if(info)info.textContent=paperInfo(d);return}
 if(!el.id.startsWith('filter-'))return;
 const key=el.id.slice(7);filters[key]=key==='weak'?el.checked:el.value;if(key==='subject')filters.topic='';questionPage=0;render();document.getElementById(el.id)?.focus()
});
let priorPage='',lastResume='';
window.addEventListener('hashchange',async()=>{
 try{await flush()}catch{}
 const [page,id]=phasePath();
 if(priorPage!==page){filters.year='';filters.weak=false;questionPage=0;if(priorPage==='pyqs'&&page!=='question')filters.type=''}
 priorPage=page;if(page!=='ai-tutor'){tutorResult=null;tutorText=''}
 render();window.scrollTo(0,0);
 if(state&&page==='learn'&&findT(id)&&lastResume!==id){try{await act('resume',{topic:id});state.last_topic=id;lastResume=id}catch(err){notify(err.message)}}
});
window.addEventListener('resize',drawSurface);matchMedia('(prefers-color-scheme: dark)').addEventListener('change',()=>{if(state?.settings.theme==='system')document.documentElement.dataset.theme=matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'});
for(const ev of ['keydown','pointerdown','scroll','input'])document.addEventListener(ev,()=>{lastInteraction=Date.now()},{passive:true,capture:true});
setInterval(()=>{const [p,id]=phasePath();if(state&&document.visibilityState==='visible'&&Date.now()-lastInteraction<75000&&(p==='learn'&&findT(id)||p==='session'&&runView?.status==='active'))act('heartbeat',{topic:p==='learn'?id:null,sid:runView?.id}).catch(()=>{})},30000);
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='hidden'&&pendingDraft)flush().catch(()=>{});if(document.visibilityState==='visible'&&runView?.deadline)updateTimer()});
function paperInfo(d){if(!d)return '';return [d.year+' paper',d.question_count+' questions',d.duration?d.duration+' minutes printed in source':'Set an optional practice timer',d.total_marks?d.total_marks+' marks':'',d.section_marks?'Part A '+d.section_marks.A+' · Part B '+d.section_marks.B:''].filter(Boolean).join(' · ')}
async function boot(){try{await reload();const [p,id]=phasePath();if(p==='learn'&&findT(id))await act('resume',{topic:id})}catch(err){if(err.status===401)renderAuth();else root.innerHTML='<main id="main" class="frame"><h1>Workspace unavailable</h1><p class="error">'+esc(err.message)+'</p><button class="btn" id="retry-load">Try again</button></main>';$('#retry-load')?.addEventListener('click',boot)}}
boot();
