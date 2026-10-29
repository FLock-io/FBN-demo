"use strict";
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const number = n => n == null ? "Unavailable" : new Intl.NumberFormat("en", {notation: n>=1000000?"compact":"standard",maximumFractionDigits:1}).format(n);
const exact = n => n == null ? "Unavailable" : new Intl.NumberFormat("en").format(n);
const money = n => n == null ? "Unavailable" : new Intl.NumberFormat("en",{style:"currency",currency:"USD",maximumFractionDigits:2}).format(n);
const date = ts => ts ? new Intl.DateTimeFormat("en",{timeZone:"Asia/Macau",month:"short",day:"numeric",hour:"2-digit",minute:"2-digit",hour12:false}).format(new Date(ts)) : "Unavailable";
const time = ts => ts ? new Intl.DateTimeFormat("en",{timeZone:"Asia/Macau",hour:"2-digit",minute:"2-digit",hour12:false}).format(new Date(ts)) : "—";
const labels = {unknown:"Unknown",coding:"Coding",research:"Research",writing:"Writing",data:"Data analysis",operations:"Operations",other:"Other",partly_done:"Partly done",accepted:"Accepted",unsuccessful:"Unsuccessful",yes:"Yes",no:"No",maybe:"Maybe",routine:"Routine",complex:"Complex",failure:"Error or failure",quota:"Quota",price:"Price",experiment:"Experiment",correction:"Correction",clarification:"Clarification",new_requirement:"New requirement",exploration:"Exploration"};
const options = (values,current,any) => `${any ? `<option value="">${esc(any)}</option>` : ""}${values.map(x=>`<option value="${x}" ${x===current?"selected":""}>${labels[x]||esc(x)}</option>`).join("")}`;
const badge = (s,text) => `<span class="badge ${esc(s)}">${esc(text||s)}</span>`;
let data=null, selected=null, member=null, eventId=null, view="companion", atlasCell=null, loading=false, loadVersion=0, loadController=null;

function params(){const q=new URLSearchParams({mode:$("#mode").value});for(const k of ["start","end","project"])if($("#"+k).value)q.set(k,$("#"+k).value);return q.toString();}
async function api(path,body,method="POST",signal){
  const response=await fetch(path, body===undefined?{signal}:{method,signal,headers:{"Content-Type":"application/json"},body:JSON.stringify({...body,mode:$("#mode").value})});
  const result=await response.json();if(!response.ok)throw Error(result.error||"The local request failed.");return result;
}
function error(e){$("#error").hidden=false;$("#error").textContent=e.message;}
function tell(text){$("#notice").textContent=text;}
async function load(quiet=false){
  const version=++loadVersion;loadController?.abort();loadController=new AbortController();loading=true;
  try{
    const result=await api("/api/data?"+params(),undefined,"GET",loadController.signal);
    if(version!==loadVersion)return;data=result;$("#error").hidden=true;
    if(!$("#start").value)$("#start").value=data.window.start;
    if(!$("#end").value)$("#end").value=data.window.end;
    const project=$("#project").value;$("#project").innerHTML='<option value="">All projects</option>'+data.projects.map(p=>`<option ${p===project?"selected":""}>${esc(p)}</option>`).join("");
    if(!data.sessions.some(s=>s.id===selected)){selected=(data.sessions.find(s=>s.kind!=="automated_review")||data.sessions[0])?.id||null;member=null;eventId=null;}
    $("#mode-badge").className="badge "+(data.mode==="actual"?"observed":"synthetic");
    $("#mode-badge").textContent=data.mode==="actual"?"Actual personal usage":"Synthetic · fictional records";
    $("#window-note").textContent=`Asia/Macau${data.window.current_day_incomplete?" · current day is incomplete":""}`;
    $("#export").href="/api/export?"+params();renderOverview();renderList();renderDetail();renderAtlas();renderLens();
    if(launchTask){const found=data.tasks.find(t=>t.id===launchTask);const seg=found?.members.find(m=>m.session_id===selected);if(seg)member=seg.member_id;launchTask=null;renderDetail();}
    setView(view);rememberTracking();
    if(!quiet)tell(data.mode==="synthetic"?"Fictional examples. Feedback here is separate from your actual usage.":`${data.sessions.length} sessions loaded. Feedback stays on this computer.`);
  }catch(e){if(e.name!=="AbortError")error(e);}finally{if(version===loadVersion)loading=false;}
}
function renderOverview(){
  const m=data.metrics,cost=data.status.sources.codexbar_cost,c=cost?.data;
  $("#metrics").innerHTML=[
    ["Captured sessions",exact(data.sessions.length),`${m.tasks} included tasks · ${m.excluded} excluded`],
    ["Captured session tokens",number(data.reconciliation.local_tokens),`${exact(data.reconciliation.local_tokens)} known tokens · includes automated reviews`],
    ["CodexBar estimated cost",data.mode==="synthetic"?"Fictional mode":money(c?.totals?.totalCost),c?`${c.reportingPeriod||"Reported window"} · all projects · ${cost.status}${c.coverage?.unpriced?" · some usage unpriced":""}`:"Cost source unavailable"],
    ["Outcome coverage",m.tasks?`${Math.round(100*m.outcome_coverage)}%`:"No tasks",`${m.known_outcomes}/${m.tasks} known · ${m.unknown_outcomes} unknown`]
  ].map(([title,value,note])=>`<div class="metric"><span class="label">${title}</span><strong>${value}</strong><small>${esc(note)}</small></div>`).join("");
  if(data.mode==="synthetic"){
    $("#source-summary").textContent="Synthetic demonstration · no account or source claims";
    $("#sources").innerHTML='<article>All records in this mode are fictional. No personal records are shown in this mode.</article>';
    $("#refresh").disabled=false;$("#refresh").textContent="Reload examples";
    return;
  }
  const names={codex_logs:"Codex session records",codexbar_cost:"CodexBar token & cost history",codexbar_usage:"CodexBar account usage"};
  $("#source-summary").textContent="Source health · "+Object.entries(data.status.sources).map(([k,s])=>`${names[k]}: ${s.status}`).join(" · ");
  $("#sources").innerHTML=Object.entries(data.status.sources).map(([k,s])=>{
    let detail="";
    if(k==="codex_logs") detail=`${s.data?.files??0} source files · ${s.data?.pending_lines??0} trailing lines waiting for completion. ${s.partial?"Some files could not be read.":""}`;
    if(k==="codexbar_cost") detail=s.data?`${exact(s.data.totals?.totalTokens)} tokens · ${money(s.data.totals?.totalCost)} list-price estimate. ${s.data.reportingPeriod||"Reported window"}; all projects. Snapshot: ${date(s.data.updatedAt)}. Comparison: ${data.reconciliation.status.replaceAll("_"," ")}. ${data.reconciliation.note} Per-session cost is unavailable.`:"No cost snapshot is available.";
    if(k==="codexbar_usage") detail=s.data?.windows?.length?s.data.windows.map(w=>`${w.windowMinutes===10080?"Weekly":w.windowMinutes===300?"Five-hour":w.name} window: ${w.usedPercent??"unknown"}% used${w.resetsAt?` · resets ${date(w.resetsAt)}`:""}`).join(" · "):"Quota windows are unavailable. Local session capture continues independently.";
    return `<article><h3>${names[k]}</h3>${badge(s.status)}<p>${esc(detail)}</p><p class="muted">Last good capture: ${date(s.last_good_at)}<br>Last attempt: ${date(s.checked_at)}${s.error?`<br>Reason: ${esc(s.error.replaceAll("_"," "))}`:""}</p></article>`;
  }).join("");
  $("#refresh").disabled=data.status.refreshing;$("#refresh").textContent=data.status.refreshing?"Refreshing…":"Refresh sources";
}
function currentSession(){return data.sessions.find(s=>s.id===selected);}
function currentSegment(){const s=currentSession();if(!s)return null;const seg=s.segments.find(m=>m.member_id===member)||s.segments[0];member=seg?.member_id;return seg;}
function currentTask(){const seg=currentSegment();return data.tasks.find(t=>t.id===seg?.id);}
function renderList(){
  const needle=$("#search").value.toLowerCase();const items=data.sessions.filter(s=>`${s.project} ${s.status} ${s.configurations.join(" ")}`.toLowerCase().includes(needle));
  $("#session-list").innerHTML=items.length?items.map(s=>`<button class="session-row" data-session="${s.id}" aria-selected="${s.id===selected}"><strong>${esc(s.project)}</strong><small>${date(s.started_at)} · ${s.turns.length} turns${s.kind==="automated_review"?" · automated review":""}</small><small>${esc(s.configurations.join(" / "))}</small>${badge(s.status)} <span class="small">${number(s.resources.total_tokens)} tokens</span></button>`).join(""):'<div class="empty">No matching sessions. Change the filter or refresh the selected window.</div>';
  $("#session-list").querySelectorAll("button").forEach(b=>b.onclick=()=>selectSession(b.dataset.session));
}
function selectSession(id){selected=id;member=null;eventId=null;renderList();renderDetail();renderLens();}
function renderDetail(){
  const s=currentSession(),t=currentTask(),segment=currentSegment();
  if(!s||!t){$("#session-detail").innerHTML='<div class="panel empty">Your sessions will appear here after the first capture. Source status above explains any unavailable input.</div>';return;}
  const elapsed=s.ended_at?Math.max(0,(new Date(s.ended_at)-new Date(s.started_at))/60000):null;
  const f=t.feedback;const linkTargets=data.tasks.filter(x=>x.id!==t.id);
  $("#session-detail").innerHTML=`
    <article class="panel"><div class="detail-head"><div><p class="eyebrow">Captured session · ${s.mode==="actual"?"personal":"fictional"}</p><h2>${esc(s.project)}</h2><p class="muted small">Session began ${date(s.started_at)} · activity in this window from ${date(s.activity_at)} · ${s.turns.length} turns · ${s.resource_coverage} have known usage</p></div>${badge(s.status)}</div>
    <div class="resource-row"><div><strong title="${exact(s.resources.total_tokens)}">${number(s.resources.total_tokens)}</strong><small>Known tokens</small></div><div><strong>${number(s.resources.cached_input_tokens)}</strong><small>Cached input (subset)</small></div><div><strong>${number(s.resources.output_tokens)}</strong><small>Output tokens</small></div><div><strong>${elapsed===null?"Unknown":`${Math.round(elapsed)} min`}</strong><small>Elapsed · not active time</small></div></div>
    <div class="fingerprint"><h3>Configuration fingerprint</h3><dl><dt>Reported setups</dt><dd>${esc(s.configurations.join(" / "))}</dd><dt>Host / runtime</dt><dd>${esc(s.host)} / ${esc(s.runtime)}</dd><dt>Provider label</dt><dd>${esc(s.provider)}</dd><dt>Permissions</dt><dd>${esc([...new Set(s.turns.map(t=>`${t.permission?.sandbox||"unknown"} / ${t.permission?.approval_policy||"unknown"}`))].join(" · "))} (sandbox / approval policy)</dd><dt>Tool inventory</dt><dd>Observed calls shown by turn; full enabled plugin/skill bundle is unknown.</dd><dt>Session cost</dt><dd>Unavailable. CodexBar cost is shown at its reported aggregate scope.</dd></dl></div>
    <div class="table-wrap"><table><caption class="note">Turns and configuration changes. System completion does not mean user acceptance.</caption><thead><tr><th>Turn</th><th>Configuration</th><th>Tokens</th><th>System status</th></tr></thead><tbody>${s.turns.map(turn=>`<tr><td><button class="turn-btn" data-turn="${turn.id}">Turn ${turn.number}</button><br><small>${time(turn.started_at)}</small></td><td>${esc(turn.model)}<br><span class="muted">${esc(turn.effort)} · ${Object.values(turn.tools).reduce((a,b)=>a+b,0)} tool calls</span></td><td title="${exact(turn.resources.total_tokens)}">${number(turn.resources.total_tokens)}<br><span class="muted">${esc(turn.resource_source.replaceAll("_"," "))}${turn.coverage_note?" · lower bound":""}</span></td><td>${badge(turn.status)}</td></tr>`).join("")}</tbody></table></div>${s.issues.length?`<p class="note">Coverage notes: ${s.issues.map(x=>esc(x.replaceAll("_"," "))).join(", ")}</p>`:""}${s.turns.filter(t=>t.coverage_note).map(t=>`<p class="note">Turn ${t.number}: ${esc(t.coverage_note)}</p>`).join("")}</article>
    <article class="panel"><div class="detail-head"><div><p class="eyebrow">Your optional feedback</p><h2>What happened with this task?</h2></div>${badge("",t.linked?`Linked · ${t.members.length} segments`:segment.boundary+" boundary")}</div>
    <label>Task segment<select id="segment">${s.segments.map((m,i)=>`<option value="${m.member_id}" ${member===m.member_id?"selected":""}>Task ${i+1} · ${m.turn_ids.length} turns${data.tasks.find(t=>t.id===m.id)?.linked?" · linked":""}</option>`).join("")}</select></label>
    ${t.linked?`<p class="note">This logical task spans ${t.members.length} segments. Feedback applies to the linked task. ${t.members.map(m=>esc(m.project)).join(" · ")}</p>`:""}
    <form id="feedback"><div class="form-grid"><label>Category<select name="category">${options(["unknown","coding","research","writing","data","operations","other"],f.category)}</select></label><label>Difficulty<select name="difficulty">${options(["unknown","routine","complex"],f.difficulty)}</select></label><label>Outcome<select name="outcome">${options(["unknown","accepted","partly_done","unsuccessful"],f.outcome)}</select></label><label>Corrective follow-ups<input name="corrections" type="number" min="0" max="10000" value="${f.corrections??""}" placeholder="Unknown"></label><label>Would use again?<select name="reuse">${options(["unknown","yes","maybe","no"],f.reuse)}</select></label><label>Overall experience (1–10)<input name="experience_score" type="number" min="1" max="10" value="${f.experience_score??""}" placeholder="Unknown"></label><label>Configuration switch reason<select name="switch_reason">${options(["unknown","failure","quota","price","experiment","other"],f.switch_reason)}</select></label></div>
    <p class="note">${t.reviewed_corrections} follow-ups reviewed as corrections · ${t.unreviewed_followups} follow-ups still unreviewed. Leave the count blank when unknown.</p><div class="form-actions"><button class="primary" type="submit">Save feedback</button><label class="checkbox"><input type="checkbox" name="excluded" ${f.excluded?"checked":""}>Exclude from task metrics</label><button type="button" id="reset-feedback">Reset feedback</button></div></form>
    <div class="rule boundary-grid"><div><h3>Split at a turn</h3><p class="small muted">Start a separate objective at a later turn. Existing feedback stays attached to its segment.</p><label>Boundary turn<select id="split-turn">${s.turns.slice(1).map(turn=>`<option value="${turn.id}">Turn ${turn.number} · ${time(turn.started_at)}</option>`).join("")||'<option value="">No later turns</option>'}</select></label><div class="actions"><button id="split" ${s.turns.length<2?"disabled":""}>Split task</button><button id="unsplit" ${s.turns.length<2?"disabled":""}>Remove boundary</button></div></div>
    <div><h3>Link across chats</h3><p class="small muted">Continue the same objective in another segment. The target task's feedback becomes shared.</p><label>Existing task<select id="link-target">${linkTargets.map(x=>`<option value="${x.id}">${esc(x.members[0].project)} · ${esc(labels[x.feedback.category])} · ${x.id.slice(0,6)}</option>`).join("")||'<option value="">No other task</option>'}</select></label><div class="actions"><button id="link" ${!linkTargets.length?"disabled":""}>Link task</button><button id="unlink">Unlink segment</button></div></div></div>
    <p class="note">Feedback is saved locally. Reset, exclude, split, and link never modify your Codex source records.</p></article>`;
  $("#segment").onchange=()=>{member=$("#segment").value;renderDetail();};
  $("#feedback").onsubmit=async e=>{e.preventDefault();const form=new FormData(e.target),body=Object.fromEntries(form);body.corrections=form.get("corrections")===""?null:Number(form.get("corrections"));body.experience_score=form.get("experience_score")===""?null:Number(form.get("experience_score"));body.excluded=e.target.excluded.checked;await mutate(`/api/tasks/${t.id}/feedback`,body,"Feedback saved.","PUT");};
  $("#reset-feedback").onclick=()=>mutate(`/api/tasks/${t.id}/feedback`,{},"Feedback reset to unknown.","PUT");
  for(const [id,remove] of [["split",false],["unsplit",true]])$("#"+id).onclick=()=>mutate("/api/split",{session_id:s.id,turn_id:$("#split-turn").value,remove},remove?"Boundary removed. Previous segment feedback remains stored.":"Task split. The new segment starts with unknown feedback.");
  $("#link").onclick=()=>mutate("/api/link",{member_id:member,target_id:$("#link-target").value},"Task segments linked. Review the shared outcome.");
  $("#unlink").onclick=()=>mutate("/api/link",{member_id:member,target_id:null},"Segment unlinked; its previous feedback is restored.");
  $("#session-detail").querySelectorAll("[data-turn]").forEach(b=>b.onclick=()=>{const ev=s.events.find(e=>e.turn_id===b.dataset.turn);eventId=ev?.id;setView("lens");});
}
async function mutate(path,body,message,method){try{await api(path,body,method);await load(true);tell(message);}catch(e){error(e);}}
function setView(name){view=name;const context=document.getElementById("captured-context");if(context)context.hidden=name==="session-review";for(const el of document.querySelectorAll(".top-actions,#notice"))el.hidden=name==="session-review";if(name==="session-review")window.ensureSessionReview?.();rememberTracking();document.querySelectorAll(".view").forEach(v=>v.hidden=v.id!==name);document.querySelectorAll("[data-view]").forEach(b=>{b.classList.toggle("active",b.dataset.view===name);b.setAttribute("aria-pressed",String(b.dataset.view===name));});if(name==="lens")renderLens();if(name==="atlas")renderAtlas();}
function renderAtlas(){
  const category=$("#atlas-category").value,difficulty=$("#atlas-difficulty").value,threshold=Number($("#threshold").value||0);
  const tasks=data.tasks.filter(t=>!t.feedback.excluded&&(!category||t.feedback.category===category)&&(!difficulty||t.feedback.difficulty===difficulty));
  const configs=[...new Set(tasks.map(t=>t.configurations.length===1?t.configurations[0]:"Mixed configurations"))].sort();
  const categories=[...new Set(tasks.map(t=>t.feedback.category))].sort();
  if(!tasks.length){$("#atlas-content").innerHTML='<div class="panel empty">No tasks match this category and difficulty.</div>';return;}
  const name=t=>t.configurations.length===1?t.configurations[0]:"Mixed configurations";
  const content=`<div class="panel"><div class="legend"><span><i class="dot"></i>Confirmed low-repair acceptance</span><span>Known correction count ≤ ${threshold}</span><span>${tasks.length} tasks in this filter</span></div><div class="table-wrap"><table class="atlas-table"><thead><tr><th>Task category</th>${configs.map(c=>`<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${categories.map(cat=>`<tr><th>${esc(labels[cat])}</th>${configs.map(c=>{const group=tasks.filter(t=>t.feedback.category===cat&&name(t)===c);const low=group.filter(t=>t.feedback.outcome==="accepted"&&t.feedback.corrections!==null&&t.feedback.corrections<=threshold).length;const known=group.filter(t=>t.feedback.outcome!=="unknown").length;return `<td>${group.length?`<button class="atlas-cell ${atlasCell?.cat===cat&&atlasCell?.config===c?"selected":""}" data-cat="${cat}" data-config="${esc(c)}"><strong>${Math.round(100*low/group.length)}%</strong><small>${low}/${group.length} confirmed · ${known} outcomes known</small><small>${group.length-known} unknown outcomes · descriptive sample</small></button>`:'<span class="muted">No tasks</span>'}</td>`;}).join("")}</tr>`).join("")}</tbody></table></div><p class="note">A missing outcome or correction count cannot qualify as low-repair acceptance. Linked tasks count once and retain all captured members when a project is filtered. Mixed configurations are shown separately.</p></div><div class="panel rule"><h3>Inspect tasks</h3><div id="atlas-tasks"></div></div>`;
  $("#atlas-content").innerHTML=content;
  const counts=tasks.map(t=>t.feedback.corrections).filter(x=>x!==null).sort((a,b)=>a-b),median=counts.length?(counts[Math.floor((counts.length-1)/2)]+counts[Math.floor(counts.length/2)])/2:null;
  const answered=tasks.filter(t=>t.feedback.reuse!=="unknown"),yes=answered.filter(t=>t.feedback.reuse==="yes").length;
  const quality=document.createElement("div");quality.className="grid three";
  quality.innerHTML=`<div class="metric"><span class="label">Would use again</span><strong>${answered.length?Math.round(100*yes/answered.length)+"%":"Unknown"}</strong><small>${yes}/${answered.length} answered yes · ${tasks.length-answered.length} unanswered</small></div><div class="metric"><span class="label">Median corrective follow-ups</span><strong>${median??"Unknown"}</strong><small>${counts.length}/${tasks.length} tasks have an explicit count</small></div><div class="metric"><span class="label">Estimated cost / accepted task</span><strong>Unavailable</strong><small>Individual task costs are not exposed by the installed CodexBar payload.</small></div>`;
  $("#atlas-content").prepend(quality);
  function inspect(){const rows=atlasCell?tasks.filter(t=>t.feedback.category===atlasCell.cat&&name(t)===atlasCell.config):tasks;$("#atlas-tasks").innerHTML=rows.map(t=>`<div class="task-row"><div><strong>${esc(t.members.map(m=>m.project).join(" / "))}</strong><span class="small muted">${esc(labels[t.feedback.category])} · ${esc(labels[t.feedback.outcome])} · ${t.feedback.corrections??"unknown"} corrections · ${t.members.length} segments</span></div><button data-task="${t.id}">Open task</button></div>`).join("")||'<p class="muted">No task in the selected cell.</p>';$("#atlas-tasks").querySelectorAll("button").forEach(b=>b.onclick=()=>{const task=data.tasks.find(t=>t.id===b.dataset.task);selected=task.members[0].session_id;member=task.members[0].member_id;renderList();renderDetail();setView("companion");});}
  $("#atlas-content").querySelectorAll(".atlas-cell").forEach(b=>b.onclick=()=>{atlasCell={cat:b.dataset.cat,config:b.dataset.config};renderAtlas();});inspect();
}
const eventNames={user_message:"Initial user message",user_followup:"User follow-up",tool_call:"Tool call",assistant_final:"Assistant final response",task_started:"Turn started",task_complete:"System completion",turn_aborted:"Turn interrupted",thread_settings_applied:"Settings change"};
function renderLens(){
  $("#lens-session").innerHTML=data.sessions.map(s=>`<option value="${s.id}" ${s.id===selected?"selected":""}>${esc(s.project)} · ${date(s.started_at)}</option>`).join("");
  const s=currentSession(),filter=$("#event-filter").value;
  if(!s){$("#timeline").innerHTML='<div class="empty">No captured session in this window.</div>';$("#event-detail").innerHTML='<p class="muted">Select a session to inspect its events.</p>';return;}
  const events=s.events.filter(e=>filter==="all"||e.type===filter||filter==="system"&&!["user_message","user_followup","tool_call","assistant_final"].includes(e.type));
  if(!events.some(e=>e.id===eventId))eventId=(events.find(e=>e.type==="user_followup")||events[0])?.id;
  $("#timeline").innerHTML=`<h3>${events.length} events</h3><p class="note">Metadata only · conversation text and tool arguments are not collected.</p><div class="timeline-scroll">${events.map(e=>`<div class="event"><time>${time(e.timestamp)}</time><button data-event="${e.id}" class="${e.id===eventId?"selected":""} ${e.intent==="correction"?"correction":""}"><strong>${esc(eventNames[e.type]||e.type)}</strong><small>${e.tool?esc(e.tool):`Turn ${s.turns.find(t=>t.id===e.turn_id)?.number||"?"}`}</small>${e.type==="user_followup"?badge(e.intent==="correction"?"interrupted":"",labels[e.intent]):""}</button></div>`).join("")||'<p class="muted">No matching events.</p>'}</div>`;
  $("#timeline").querySelectorAll("button").forEach(b=>b.onclick=()=>{eventId=b.dataset.event;renderLens();});
  const e=events.find(e=>e.id===eventId),turn=s.turns.find(t=>t.id===e?.turn_id);
  if(!e){$("#event-detail").innerHTML='<p class="muted">No event selected.</p>';return;}
  $("#event-detail").innerHTML=`<p class="eyebrow">Observed interaction</p><h2>${esc(eventNames[e.type]||e.type)}</h2><p class="muted small">${date(e.timestamp)} · Turn ${turn?.number||"?"}</p><div class="fingerprint"><dl><dt>Model label</dt><dd>${esc(turn?.model||"unknown")}</dd><dt>Effort</dt><dd>${esc(turn?.effort||"unknown")}</dd><dt>Observed tool</dt><dd>${esc(e.tool||"Not a tool call")}</dd><dt>System state</dt><dd>${esc(turn?.status||"unknown")}</dd><dt>First-token delay</dt><dd>${turn?.first_token_ms==null?"Unavailable":`${Math.round(turn.first_token_ms)} ms`} for this turn</dd></dl></div>${e.type==="user_followup"?`<div class="rule"><h3>How should this follow-up count?</h3><p class="small muted">Use your recollection of the task. This is a reviewed label, not an automatic judgment.</p><div class="label-buttons">${["unknown","correction","clarification","new_requirement","exploration"].map(x=>`<button data-intent="${x}" class="${e.intent===x?"active":""}">${labels[x]}</button>`).join("")}</div><p class="note">Correction repairs an error. A new requirement changes the task; clarification supplies missing information.</p></div>`:'<p class="note">Captured system events and tool calls are not acceptance evidence. Optional task feedback lives in the Companion.</p>'}`;
  $("#event-detail").querySelectorAll("[data-intent]").forEach(b=>b.onclick=()=>mutate("/api/label",{event_id:e.id,intent:b.dataset.intent},"Interaction label saved."));
}
let launchTask=null;
function rememberTracking(){
  if(!data)return;
  const start=$('#start').value,end=$('#end').value;
  try{sessionStorage.setItem('fbn-tracking-state',JSON.stringify({mode:data.mode,start,end,project:$('#project').value,selected,member,view}));}catch(_){}
  const link=document.querySelector('.product-modes a[href^="/observatory/"]');
  const requestedSource=new URLSearchParams(location.search).get('source');
  const source=['demo','community','personal','enriched'].includes(requestedSource)?requestedSource:'demo';
  const context=new URLSearchParams({mode:data.mode,source,start,end});
  if($('#project').value)context.set('project',$('#project').value);
  if(link)link.href='/observatory/index.html?'+context;
  for(const [id,path] of [['workflow','/workflow.html'],['task-summary','/batch-review/index.html'],['task-analytics','/task-analytics.html']]){const tab=document.querySelector(`.product-modes [data-section="${id}"]`);if(tab)tab.href=path+'?'+context;}
}
let savedTracking={};try{savedTracking=JSON.parse(sessionStorage.getItem('fbn-tracking-state')||'{}');}catch(_){}
const launchQuery=new URLSearchParams(location.search);
for(const key of ['mode','start','end','project']){const value=launchQuery.get(key)??savedTracking[key];if(value&&key!=='project')$('#'+key).value=value;}
selected=launchQuery.get('session')||savedTracking.selected||null;member=savedTracking.member||null;
view=launchQuery.get('view')||savedTracking.view||'companion';if(!['companion','atlas','lens','session-review'].includes(view))view='companion';
launchTask=launchQuery.get('task');
if(savedTracking.project&&!launchQuery.get('session')){$('#project').append(new Option(savedTracking.project,savedTracking.project));$('#project').value=savedTracking.project;}
window.addEventListener('pagehide',rememberTracking);
$("#atlas-category").innerHTML=options(["unknown","coding","research","writing","data","operations","other"],"","Any category");
$("#mode").onchange=()=>{selected=null;member=null;atlasCell=null;$("#project").value="";$("#mode-badge").textContent="Switching data source…";$("#metrics").innerHTML="";$("#sources").innerHTML="";$("#session-list").innerHTML="";$("#session-detail").innerHTML="";$("#timeline").innerHTML="";$("#event-detail").innerHTML="";$("#atlas-content").innerHTML="";load();};
$("#apply").onclick=async()=>{selected=null;await load();if(data?.mode==="actual"){try{await api("/api/refresh",{start:$("#start").value,end:$("#end").value});tell("Importing the selected window. Healthy sources stay visible.");}catch(e){error(e);}}};$("#project").onchange=()=>{selected=null;load();};
$("#search").oninput=()=>data&&renderList();
document.querySelectorAll("[data-view]").forEach(b=>b.onclick=()=>(data||b.dataset.view==="session-review")&&setView(b.dataset.view));
for(const id of ["atlas-category","atlas-difficulty","threshold"])$("#"+id).onchange=()=>{atlasCell=null;if(data)renderAtlas();};
$("#threshold").oninput=()=>{atlasCell=null;if(data)renderAtlas();};
$("#lens-session").onchange=()=>selectSession($("#lens-session").value);$("#event-filter").onchange=()=>{eventId=null;renderLens();};
$("#refresh").onclick=async()=>{if($("#mode").value==="synthetic"){await load();return;}try{await api("/api/refresh",{start:$("#start").value,end:$("#end").value});tell("Refreshing independently. Last-good values remain visible.");$("#refresh").disabled=true;await load(true);}catch(e){error(e);}};
let capturedActive=false;
window.FBNCapturedTools={
  activate(){capturedActive=true;if(data)setView(view);else load();},
  deactivate(){capturedActive=false;},
};
setInterval(async()=>{if(!capturedActive||$("#mode").value!=="actual"||document.activeElement?.closest("#feedback"))return;try{const status=await api("/api/status");if(status.last_refresh!==data?.status.last_refresh||status.refreshing!==data?.status.refreshing)await load(true);}catch(e){error(e);}},5000);
