/* Illustrative navigation artwork, shared by conceptual and saved-data overviews. */
(() => {
  const ink='#182c2b', muted='#61706b', line='#d8dfd8';
  const teal='#287f72', orange='#d87b41', purple='#7871b4', blue='#4486ad';
  const rect=(x,y,w,h,fill,extra='')=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="5" fill="${fill}" ${extra}/>`;
  const text=(x,y,value,extra='')=>`<text x="${x}" y="${y}" fill="${muted}" font-size="10" ${extra}>${value}</text>`;
  const rule=(x1,y1,x2,y2,stroke=line,extra='')=>`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${stroke}" ${extra}/>`;
  const dot=(x,y,r,fill,extra='')=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" ${extra}/>`;
  const frame=()=>rect(10,8,340,174,'white',`stroke="${line}"`);
  const heading=value=>text(24,30,value,`style="fill:${ink};font-weight:650"`);
  const drawings={
    '01-task-atlas':()=>frame()+heading('Task fit matrix')+
      ['Sol · mid','Astra · high','Sol · high'].map((label,i)=>text(145+i*76,53,label,'text-anchor="middle"')).join('')+
      ['Code repair','Research','Writing'].map((label,row)=>text(24,82+row*37,label)).join('')+
      [[58,33,50],[25,67,42],[33,17,58]].map((row,y)=>row.map((value,x)=>
        rect(110+x*76,62+y*37,68,31,teal,`opacity="${.15+value/100}" ${x===1&&y===1?`stroke="${ink}" stroke-width="2"`:''}`)+
        text(144+x*76,82+y*37,value+'%',`text-anchor="middle" style="fill:${value>=50?'white':ink};font-weight:650"`)).join('')).join(''),

    '02-interaction-lens':()=>frame()+heading('Interaction timeline')+
      rule(36,49,36,159,orange,'stroke-width="2"')+
      [[54,'Task started'],[86,'Tool completed'],[118,'User follow-up'],[150,'Outcome reviewed']].map(([y,label],i)=>
        (i===2?rect(23,y-14,185,27,'#fbede3'):'')+dot(36,y-3,5,i===2?orange:'#c8d4cd')+
        text(51,y,label,i===2?`style="fill:${ink};font-weight:650"`:'')).join('')+
      rule(197,115,227,115,orange,'stroke-dasharray="3 3"')+
      rect(222,46,114,116,'#f8f4ee',`stroke="${line}"`)+text(234,65,'Classify follow-up',`style="fill:${ink};font-weight:650"`)+
      rect(232,77,94,22,orange)+text(241,92,'✓ Correction','style="fill:white"')+
      text(241,119,'○ Clarification')+text(241,144,'○ New scope'),

    '03-value-frontier':()=>frame()+heading('Quality / resource trade-off')+
      rect(44,47,171,100,'#e8f1eb')+rule(44,47,44,148)+rule(44,148,326,148)+
      text(44,43,'Acceptance ↑')+text(326,173,'Cost / time →','text-anchor="end"')+
      rule(220,48,220,148,blue,'stroke-dasharray="4 4"')+text(225,59,'Budget')+
      `<path d="M78 123 L154 85 L267 58" fill="none" stroke="${blue}" stroke-width="2" stroke-dasharray="4 4"/>`+
      [[78,123,9,teal],[154,85,13,purple],[267,58,10,blue],[123,132,7,blue],[191,123,8,orange]].map(([x,y,r,c])=>
        dot(x,y,r,c,'stroke="white" stroke-width="2"')).join('')+
      text(62,109,'A')+text(150,65,'B')+text(281,56,'C'),

    '04-comparison-lab':()=>frame()+
      rect(20,18,155,153,'#f6f5fa')+rect(185,18,155,153,'#f0f4fa')+
      text(33,36,'BASELINE',`style="fill:${purple};font-weight:650"`)+text(198,36,'CANDIDATE',`style="fill:${blue};font-weight:650"`)+
      text(33,57,'Sol · medium',`style="fill:${ink};font-weight:650"`)+text(198,57,'Astra · high',`style="fill:${ink};font-weight:650"`)+
      rule(33,68,161,68)+rule(198,68,326,68)+
      [[33,'58%',purple],[198,'67%',blue]].map(([x,value,c])=>text(x,98,value,`style="fill:${c};font-size:27px;font-weight:650"`)+text(x,113,'Confirmed low repair')).join('')+
      text(33,141,'1.5 repairs · 18m')+text(198,141,'1 repair · 24m')+
      rect(33,151,86,5,purple)+rect(198,151,112,5,blue),

    '05-plugin-companion':()=>frame()+heading('Codex workspace')+
      rect(22,43,185,126,'#f1f3ee')+rect(31,54,160,37,'white')+
      text(42,69,'Report is ready.',`style="fill:${ink}"`)+rect(42,78,121,3,'#d8dfd8')+
      rect(62,101,135,25,'#dcece4')+text(72,117,'Add a weekly view')+
      rect(31,137,154,20,'white')+text(42,151,'Weekly view included.')+
      rect(217,18,123,152,'#e7f0e9',`stroke="${line}"`)+text(228,36,'Task pulse',`style="fill:${ink};font-weight:650"`)+
      text(228,54,'Sol · medium')+text(228,71,'24k tokens · 2 turns')+
      rule(228,80,328,80)+text(228,97,'Did the task work?')+
      rect(228,105,100,21,teal)+text(239,119,'✓ Done','style="fill:white"')+
      text(228,143,'Would use again?')+text(228,158,'Yes    Maybe    No',`style="fill:${teal}"`),

    '06-community-experience':()=>frame()+heading('Community experience')+
      [0,1,2,3].map((v)=>rect(32+v*74,42,74,38,['#f3ecdf','#e9eee4','#e2eee7','#d5e8df'][v])).join('')+
      [[118,66,6,blue],[151,65,8,blue],[168,62,7,purple],[187,60,10,purple],[212,54,11,teal],[234,58,8,teal],[253,51,12,orange],[275,52,7,orange]].map(([x,y,r,c])=>
        dot(x,y,r,c,'stroke="white" stroke-width="1.5"')).join('')+
      [4,5,6,7,8,9].map((v,i)=>text(32+i*59,94,v,'text-anchor="middle"')).join('')+
      ['High','Medium','Low'].map((v,i)=>text(151+i*72,112,v,'text-anchor="middle"')).join('')+
      [['Astra',orange,[7.2,7.0,6.9]],['Sol',teal,[6.6,6.3,6.4]],['Luna',purple,[6.0,5.8,5.7]],['5.6 Sol',blue,[5.2,5.3,5.0]]].map(([name,c,values],row)=>
        dot(29,126+row*15,3,c)+text(38,129+row*15,name)+values.map((v,col)=>
          rect(118+col*72,117+row*15,66,13,c,'opacity=".12"')+text(151+col*72,127+row*15,v.toFixed(1),`text-anchor="middle" style="fill:${c}"`)).join('')).join(''),
  };
  window.FBNConceptPreview=id=>`<div class="concept-preview" data-preview="${id}" aria-hidden="true"><svg viewBox="0 0 360 190" focusable="false" xmlns="http://www.w3.org/2000/svg">${drawings[id]()}</svg></div>`;
})();
