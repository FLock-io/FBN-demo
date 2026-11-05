/* Consolidated dashboard over saved session analytics and matching user reviews. */
(() => {
  'use strict';
  const numeric = value => typeof value === 'number' && Number.isFinite(value);
  const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const configurationKey = (model, effort) => JSON.stringify([model || 'unknown',effort || 'unknown']);
  function aggregateRows(result, days = 60, usageWeight = 50) {
    const window = (result.activity?.windows || []).find(item => item.days === days);
    const pairs = new Map();
    const get = item => {
      const key = configurationKey(item.model,item.reasoning_effort);
      if (!pairs.has(key)) pairs.set(key,{key,model:item.model || 'unknown',reasoning_effort:item.reasoning_effort || 'unknown',usage:null,feedback:null});
      return pairs.get(key);
    };
    for (const item of window?.configurations || []) get(item).usage = item;
    for (const item of result.feedback?.configurations || []) get(item).feedback = item;
    const maximum = Math.max(0,...[...pairs.values()].map(row => numeric(row.usage?.work_turns) ? row.usage.work_turns : 0));
    const weight = Math.max(0,Math.min(100,usageWeight))/100;
    return [...pairs.values()].map(row => {
      const turns = row.usage?.work_turns, feedback = row.feedback?.worked_score;
      const usageScore = numeric(turns) ? maximum > 0 ? 100*turns/maximum : 0 : null;
      const feedbackScore = feedback?.answered > 0 && numeric(feedback.mean) && feedback.mean >= 1 && feedback.mean <= 5 ? (feedback.mean-1)*25 : null;
      const aggregateScore = numeric(usageScore) && numeric(feedbackScore) ? weight*usageScore+(1-weight)*feedbackScore : null;
      return {...row,usageScore,feedbackScore,aggregateScore};
    }).sort((a,b) => (b.aggregateScore ?? -1)-(a.aggregateScore ?? -1) || a.key.localeCompare(b.key));
  }
  function chooseConfigurations(selected,key,checked) {
    if (!checked) return selected.filter(item => item !== key);
    return selected.includes(key) ? [...selected] : selected.length >= 3 ? [...selected] : [...selected,key];
  }
  function taskStats(tasks) {
    return {n:tasks.length,known:tasks.filter(task => task.feedback?.outcome && task.feedback.outcome !== 'unknown').length,low:tasks.filter(task => task.feedback?.outcome === 'accepted' && numeric(task.feedback.corrections) && task.feedback.corrections <= 1 && task.feedback.corrections >= 0).length};
  }
  function classificationRows(sessions, chosen) {
    const categories = [...new Set(sessions.map(session => session.category || 'unknown'))].sort();
    const complexity = session => ['routine','complex'].includes(session.complexity) ? session.complexity : 'unknown';
    return categories.flatMap(category => ['routine','complex','unknown'].map(level => {
      const group = sessions.filter(session => (session.category || 'unknown') === category && complexity(session) === level);
      if (!group.length) return null;
      return {category, complexity:level, cells:chosen.map(row => {
        const matches = group.filter(session => (session.configurations || []).some(config => configurationKey(config.model,config.reasoning) === row.key));
        const scores = matches.map(session => session.review?.worked_score).filter(score => numeric(score) && score >= 1 && score <= 5);
        return {sessions:matches.length, answered:scores.length, mean:scores.length ? scores.reduce((sum,score) => sum+score,0)/scores.length : null};
      })};
    }).filter(Boolean));
  }
  const overlapNote = 'Mixed-configuration session rows overlap. A session-level rating does not attribute the result to one model.';
  if (typeof module !== 'undefined' && module.exports) module.exports = {configurationKey,aggregateRows,chooseConfigurations,taskStats,classificationRows,overlapNote};
  if (typeof document === 'undefined') return;
  const $ = id => document.getElementById(id), app = $('app');
  const query = new URLSearchParams(location.search);
  const demo = query.get('source') === 'enriched' || query.get('mode') === 'synthetic' || (['demo','community'].includes(query.get('source')) && query.get('mode') !== 'actual');
  const colors = ['#649174','#778cc0','#bf9366','#a48bb6','#79a9a0','#c5b067'];
  let latest = null, rows = [], selected = [], sourceMetric = 'aggregateScore', days = 60, weight = 50;
  const number = value => numeric(value) ? new Intl.NumberFormat('en',{maximumFractionDigits:1}).format(value) : 'Unavailable';
  const ratio = (yes,total) => numeric(yes) && numeric(total) && total > 0 ? `${Math.round(100*yes/total)}%` : 'Unavailable';
  const name = row => `${row.model} · ${row.reasoning_effort}`;
  const configName = row => `<strong>${escape(row.model)}</strong><small>${escape(row.reasoning_effort)} reasoning</small>`;
  function sample() {
    const configs = [ ['Atlas','high',92,8,4.4,7,6,1,1],['Atlas','medium',64,7,4.1,5,5,2,0],['Birch','high',48,6,4.6,6,5,1,0],['Birch','low',31,5,3.6,3,3,1,1],['Cedar','medium',24,5,4.0,4,3,2,0] ];
    const sessions = configs.flatMap(([model,reasoning,turns,n,score,yes,positive,neutral,negative],i) => Array.from({length:n},(_,j) => ({id:`fictional-${i}-${j}`,category:['coding','research','writing'][j%3],complexity:j%2?'complex':'routine',configurations:[{model,reasoning}],review:{worked_score:Math.max(1,Math.min(5,Math.round(score))),will_use:j<yes,happy_with_work:j<positive?'positive':j<positive+neutral?'neutral':'negative'}})));
    const activity = {as_of:'Illustrative period',timezone:'Asia/Shanghai',windows:[7,30,60].map(d => ({days:d,work_turns:configs.reduce((sum,c) => sum+Math.round(c[2]*d/60),0),distinct_sessions:d===60?31:d===30?15:6,configurations:configs.map(([model,reasoning_effort,turns,n]) => ({model,reasoning_effort,work_turns:Math.round(turns*d/60),sessions:Math.max(1,Math.round(n*d/60))}))}))};
    const feedback = {configurations:configs.map(([model,reasoning_effort,turns,n,mean,yes,positive,neutral,negative]) => ({model,reasoning_effort,session_summaries:n,reviewed_session_summaries:n,worked_score:{mean,answered:n},will_use:{yes,answered:n},satisfaction:{positive,neutral,negative,answered:n}})),overall:{review_coverage:{numerator:31,denominator:31},worked_score:{mean:4.18,answered:31}}};
    return {result:{available:true,schema:'fbn-latest-session-analytics-1',status:'complete',sessions,activity,feedback,run:{selected:31,completed:31,finished_at:null}}};
  }
  function sectionTitle(number,title,copy) { return `<div class="section-title"><div><h2><span class="number">${number}</span>${title}</h2><p>${copy}</p></div></div>`; }
  function shell() {
    const overall = latest?.feedback?.overall || {}, window = latest?.activity?.windows?.find(item => item.days === days), run = latest?.run || {};
    app.innerHTML = `<section class="hero"><div><p class="eyebrow">Your model experience, together</p><h1>FBN dashboard</h1><p>See what you use, how it works out, and which configuration fits your next task.</p></div><div class="source-control"><label class="field">Evidence source<select id="evidence-source"><option value="actual">My saved analytics</option><option value="sample">Illustrative example</option></select></label><p class="source-note">${demo?'Fictional examples · no personal records':'Personal evidence · one local participant'}</p></div></section>
      ${latest?.stale || latest?.status === 'partial' ? `<div class="banner" role="status">${escape(latest.message || 'This saved analysis needs attention.')} ${latest.stale?(window.FBN_SNAPSHOT?'Saved results were stale at export. Updating this frozen view requires a new local analysis, export and deployment.':'Results are stale; refresh task analytics to include current inputs.'):''}</div>`:''}
      <div class="summary-strip"><div class="summary-item"><span>Selected sessions</span><strong>${number(run.selected ?? latest?.sessions?.length)}</strong><small>${number(run.completed ?? latest?.sessions?.length)} analyzed</small></div><div class="summary-item"><span>Work turns · last ${days} days</span><strong>${number(window?.work_turns)}</strong><small>One turn = one assistant work cycle</small></div><div class="summary-item"><span>Matching user reviews</span><strong>${number(overall.review_coverage?.numerator)}</strong><small>of ${number(overall.review_coverage?.denominator)} selected summaries</small></div><div class="summary-item"><span>Worked as intended</span><strong>${number(overall.worked_score?.mean)} <small>/ 5</small></strong><small>${number(overall.worked_score?.answered)} recorded answers</small></div></div>
      <section class="section" id="aggregate-experience">${sectionTitle('01','Aggregate experience','A combined view of usage and your feedback. Switch the source to inspect each contribution.')}<div class="experience-layout"><div class="panel"><div class="panel-head"><div class="segmented" aria-label="Experience value source"><button data-metric="aggregateScore">Aggregate</button><button data-metric="usageScore">Usage</button><button data-metric="feedbackScore">User feedback</button></div><label class="field">Usage window<select id="usage-days"><option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="60">Last 60 days</option></select></label></div><div id="experience-chart"></div><p class="experience-note" id="experience-note"></p></div><aside class="method"><p class="eyebrow">How it adds up</p><h3>Usage + worked score</h3><label class="weight-label" for="usage-weight"><span id="weight-caption"></span><input id="usage-weight" type="range" min="0" max="100" step="10" value="50"></label><p>Usage is relative activity, not task quality. This adjustable score is a starting point for exploration.</p><details><summary>View formula &amp; evidence</summary><p>Usage = work turns ÷ highest configuration turn count × 100 in the selected window.<br>Feedback = (mean worked score − 1) ÷ 4 × 100.<br>Aggregate = usage × usage weight + feedback × feedback weight.</p><p>Both sources are required. Missing feedback stays unavailable. Feedback includes all selected sessions, while usage uses the selected time window. ${overlapNote}</p></details></aside></div><div id="configuration-matrix"></div></section>
      <section class="section" id="comparison-view">${sectionTitle('02','Comparison view','Choose up to three model + reasoning configurations to compare the same measures.')}<div class="panel"><div class="compare-controls"><div><div class="config-options" id="config-options"></div><div class="limit-status" id="selection-status" role="status"></div></div></div><div id="comparison-table" class="table-wrap"></div><p class="table-note">User feedback covers all selected session summaries. ${overlapNote}</p><h3 class="subsection-label">Task type × complexity</h3><p class="table-note">Automatic classifications from all analyzed session summaries. Each cell shows matching sessions and the mean worked-as-intended review score.</p><div id="task-matrix" class="table-wrap"></div></div></section>
      <section class="section">${sectionTitle('03','Usage & feedback','The source values behind the combined view.')}<div class="split-grid"><div class="panel"><div class="subhead"><h3>Model usage</h3><span>Turns / distinct sessions</span></div><div class="table-wrap" id="usage-table"></div><p class="table-note">Rolling windows end at ${escape(latest?.activity?.as_of || 'an unavailable date')}. Distinct session counts overlap across configurations.</p></div><div class="panel"><div class="subhead"><h3>${demo?'Community feedback · example':'Your feedback'}</h3><span>${demo?'Illustrative cohort':'One participant'}</span></div><div id="feedback-distribution"></div><p class="table-note">${demo?'Fictional feedback demonstrates the intended community display.':'No community population is connected. These are your saved session reviews.'} Feedback for individual work turns is unavailable.</p></div></div></section>`;
    $('evidence-source').value = demo?'sample':'actual';
    if (window.FBN_SNAPSHOT) { $('evidence-source').closest('label').style.display = 'none'; document.querySelector('.source-note').textContent = 'Frozen personal evidence · one participant'; }
    $('evidence-source').onchange = () => { const params = new URLSearchParams({source:$('evidence-source').value === 'sample'?'demo':'personal',mode:$('evidence-source').value === 'sample'?'synthetic':'actual'});location.href=location.pathname+'?'+params; };
    $('usage-days').value=String(days); $('usage-days').onchange = () => { days=Number($('usage-days').value);refresh(); };
    $('usage-weight').value=weight; $('usage-weight').oninput = () => { weight=Number($('usage-weight').value);refresh(); };
    document.querySelectorAll('[data-metric]').forEach(button => button.onclick = () => { sourceMetric=button.dataset.metric;drawChart();drawConfigMatrix(); });
    drawAll();
  }
  function refresh(){rows=aggregateRows(latest,days,weight);drawAll();}
  function drawAll(){
    $('weight-caption').textContent=`${weight}% usage · ${100-weight}% feedback`;
    drawChart();drawSelection();drawComparison();drawUsage();drawFeedback();drawConfigMatrix();
  }
  function drawChart(){
    document.querySelectorAll('[data-metric]').forEach(button => { const active=button.dataset.metric===sourceMetric;button.classList.toggle('active',active);button.setAttribute('aria-pressed',String(active)); });
    const sorted=[...rows].sort((a,b)=>(b[sourceMetric]??-1)-(a[sourceMetric]??-1)||a.key.localeCompare(b.key));
    const maxCount=Math.max(1,...rows.map(row=>row.feedback?.worked_score?.answered||0));
    $('experience-chart').innerHTML=sorted.map((row,i)=>{const score=row[sourceMetric],count=row.feedback?.worked_score?.answered||0,diameter=12+20*Math.sqrt(count/maxCount),color=colors[[...new Set(rows.map(item=>item.model))].indexOf(row.model)%colors.length];return `<div class="rank-row"><div class="config-label"><span class="rank">${String(i+1).padStart(2,'0')}</span><div>${configName(row)}</div></div><div class="score-track" role="img" aria-label="${escape(name(row))}: ${score===null?'unavailable':number(score)+' of 100'}; ${count} feedback answers">${score===null?'':`<span class="score-bubble" style="left:${Math.max(1,Math.min(99,score))}%;width:${diameter}px;height:${diameter}px;background:${color}"></span>`}</div><div class="score-number">${score===null?'—':number(score)}</div></div>`;}).join('') || '<p class="empty-inline">No model configuration records are available.</p>';
    $('experience-note').textContent=`Scale 0–100 · bubble area indicates feedback answer count · ${sourceMetric==='usageScore'?`${days}-day work-turn usage relative to the most-used configuration`:sourceMetric==='feedbackScore'?'Worked-as-intended feedback normalized from 1–5':`${weight}% relative usage + ${100-weight}% worked-as-intended feedback`}. Missing sources appear as —. ${overlapNote}`;
  }
  function drawSelection(){
    $('config-options').innerHTML=rows.map(row=>`<label class="config-chip ${selected.includes(row.key)?'selected':''}"><input type="checkbox" data-config="${escape(row.key)}" ${selected.includes(row.key)?'checked':''}>${escape(name(row))}</label>`).join('');
    document.querySelectorAll('[data-config]').forEach(input=>input.onchange=()=>{const next=chooseConfigurations(selected,input.dataset.config,input.checked);const rejected=input.checked&&!next.includes(input.dataset.config);selected=next;drawSelection();drawComparison();$('selection-status').textContent=rejected?'Choose up to three. Remove a configuration before adding another.':`${selected.length} of 3 selected`;});
  }
  function comparisonRow(label,values){return `<tr><td>${label}</td>${values.map(value=>`<td>${value}</td>`).join('')}</tr>`;}
  function drawComparison(){
    const chosen=selected.map(key=>rows.find(row=>row.key===key)).filter(Boolean);
    if(!chosen.length){$('comparison-table').innerHTML='<p class="empty-inline">Select a configuration to compare its feedback and usage.</p>';$('task-matrix').innerHTML='';return;}
    const metrics=[['Aggregate / 100',row=>number(row.aggregateScore)],['Usage / 100',row=>number(row.usageScore)],['Feedback / 100',row=>number(row.feedbackScore)],[`${days}-day work turns`,row=>number(row.usage?.work_turns)],['Distinct sessions in window',row=>number(row.usage?.sessions)],['Reviewed / selected summaries',row=>`${number(row.feedback?.reviewed_session_summaries)} / ${number(row.feedback?.session_summaries)}`],['Would use / answered',row=>`${number(row.feedback?.will_use?.yes)} / ${number(row.feedback?.will_use?.answered)}`],['Positive / neutral / negative',row=>row.feedback?`${number(row.feedback.satisfaction?.positive)} / ${number(row.feedback.satisfaction?.neutral)} / ${number(row.feedback.satisfaction?.negative)}`:'Unavailable'],['Worked as intended / 5',row=>`${number(row.feedback?.worked_score?.mean)}<small>${number(row.feedback?.worked_score?.answered)} answers</small>`]];
    $('comparison-table').innerHTML=`<table aria-label="Configuration feedback comparison"><thead><tr><th>Measure</th>${chosen.map(row=>`<th>${configName(row)}</th>`).join('')}</tr></thead><tbody>${metrics.map(([label,get])=>comparisonRow(label,chosen.map(get))).join('')}</tbody></table>`;
    drawTaskMatrix(chosen);
  }
  function drawTaskMatrix(chosen){
    const groups = classificationRows(latest.sessions || [], chosen);
    if(!groups.length){$('task-matrix').innerHTML='<p class="empty-inline">No classified sessions are available.</p>';return;}
    $('task-matrix').innerHTML=`<table class="config-matrix" aria-label="Task type and complexity by configuration"><thead><tr><th>Task type</th><th>Task complexity</th>${chosen.map(row=>`<th>${configName(row)}</th>`).join('')}</tr></thead><tbody>${groups.map(group=>`<tr><td>${escape(group.category.replaceAll('_',' '))}</td><td>${escape(group.complexity)}</td>${group.cells.map(cell=>`<td class="matrix-cell"><strong>${cell.sessions ? `${cell.sessions} session${cell.sessions === 1 ? '' : 's'}` : '—'}</strong><small>${cell.answered ? `${number(cell.mean)} / 5 · ${cell.answered} review${cell.answered === 1 ? '' : 's'}` : cell.sessions ? 'No scored reviews' : 'No matching sessions'}</small></td>`).join('')}</tr>`).join('')}</tbody></table><p class="table-note">${latest.sessions.length} analyzed sessions. Classifications have not been human reviewed. Unknown means no classification was established. — means no matching sessions. Mixed-configuration sessions appear under each matching configuration; counts overlap. Reviews cover whole sessions.</p>`;
  }

  function drawUsage(){
    const windows=new Map((latest.activity?.windows||[]).map(window=>[window.days,window]));
    $('usage-table').innerHTML=`<table aria-label="Model configuration usage"><thead><tr><th>Configuration</th>${[7,30,60].map(d=>`<th>${d} days</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr><td>${configName(row)}</td>${[7,30,60].map(d=>{const item=windows.get(d)?.configurations?.find(item=>configurationKey(item.model,item.reasoning_effort)===row.key);return `<td>${item?number(item.work_turns)+' / '+number(item.sessions):'—'}</td>`;}).join('')}</tr>`).join('')}<tr><td>Total / distinct</td>${[7,30,60].map(d=>`<td>${number(windows.get(d)?.work_turns)} / ${number(windows.get(d)?.distinct_sessions)}</td>`).join('')}</tr></tbody></table>`;
  }
  function drawFeedback(){
    $('feedback-distribution').innerHTML=rows.map(row=>{const satisfaction=row.feedback?.satisfaction||{};if(!['positive','neutral','negative'].every(key=>numeric(satisfaction[key])))return `<div class="feedback-row"><div class="feedback-row-head"><strong>${escape(name(row))}</strong><span>Unavailable</span></div><p class="table-note">No matching experience feedback counts are available.</p></div>`;const counts=['positive','neutral','negative'].map(key=>numeric(satisfaction[key])?satisfaction[key]:0),total=counts.reduce((sum,value)=>sum+value,0);return `<div class="feedback-row"><div class="feedback-row-head"><strong>${escape(name(row))}</strong><span>${number(row.feedback?.worked_score?.mean)} / 5</span></div><div class="feedback-bar" role="img" aria-label="${escape(name(row))}: ${counts[0]} positive, ${counts[1]} neutral, ${counts[2]} negative">${['positive','neutral','negative'].map((key,i)=>`<span class="${key}" style="width:${total?100*counts[i]/total:0}%"></span>`).join('')}</div><div class="feedback-values"><span>${counts[0]} positive</span><span>${counts[1]} neutral</span><span>${counts[2]} negative</span><span>${number(row.feedback?.worked_score?.answered)} answers</span></div></div>`;}).join('');
  }
  function drawConfigMatrix(){
    const models=[...new Set(rows.map(row=>row.model))],efforts=[...new Set(rows.map(row=>row.reasoning_effort))].sort();
    $('configuration-matrix').innerHTML=`<details class="panel" style="margin-top:18px"><summary style="font-size:12px;cursor:pointer">Explore model × reasoning values</summary><div class="table-wrap" style="margin-top:15px"><table class="config-matrix" aria-label="Model and reasoning aggregate scores"><thead><tr><th>Model</th>${efforts.map(effort=>`<th>${escape(effort)}</th>`).join('')}</tr></thead><tbody>${models.map(model=>`<tr><td>${escape(model)}</td>${efforts.map(effort=>{const row=rows.find(item=>item.model===model&&item.reasoning_effort===effort);return `<td>${row?`<button type="button" class="matrix-inspect" data-inspect="${escape(row.key)}" aria-label="Inspect ${escape(name(row))} source values">${number(row[sourceMetric])}<small>${number(row.feedback?.worked_score?.answered)} answers ↗</small></button>`:'—'}</td>`;}).join('')}</tr>`).join('')}</tbody></table></div></details>`;
    document.querySelectorAll('[data-inspect]').forEach(button => button.onclick = () => { selected=[button.dataset.inspect];drawSelection();drawComparison();$('selection-status').textContent='Showing the source values for this configuration.';document.getElementById('comparison-view').scrollIntoView({behavior:'smooth',block:'start'}); });
  }
  function unavailable(message){
    app.innerHTML=`<section class="hero"><div><p class="eyebrow">Your model experience, together</p><h1>FBN dashboard</h1></div></section><section class="panel empty"><h2>No saved dashboard results yet</h2><p>${escape(message)}</p><a class="action" href="/?mode=actual&configure=1">Open task analytics</a><a class="action secondary" href="?mode=synthetic&source=demo">Explore illustrative example</a></section>`;
    if (window.FBN_SNAPSHOT) app.querySelector('.action.secondary').style.display = 'none';
  }
  async function boot(){
    if(demo){const fictional=sample();latest=fictional.result;}
    else {
      const response=await fetch('/api/task-analytics/latest',{headers:{Accept:'application/json'},cache:'no-store'});
      if(!response.ok)throw Error('Open this dashboard in the local companion to load saved session analytics.');
      latest=await response.json();
      if(latest.schema!=='fbn-latest-session-analytics-1'||!Array.isArray(latest.sessions))throw Error('The saved analytics response could not be read.');
      if(!latest.available||!latest.sessions.length){unavailable(latest.message||'Select session summaries and run task analytics to see usage and feedback here.');return;}
    }
    rows=aggregateRows(latest,days,weight);selected=rows.slice(0,3).map(row=>row.key);shell();
    const params=new URLSearchParams({source:demo?'demo':'personal',mode:demo?'synthetic':'actual'});
    document.querySelectorAll('.product-modes a,.footer a').forEach(link=>{const url=new URL(link.href,location.href);url.search=params.toString();link.href=url.pathname+url.search;});
  }
  boot().catch(error=>unavailable(error.message));
})();
