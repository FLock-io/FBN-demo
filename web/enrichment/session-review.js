"use strict";
(()=>{
  const local=['127.0.0.1','localhost'].includes(location.hostname);
  if(!local)document.querySelector('#session-review > .notice').textContent='Browser-only folder review · Files stay on your device. Download your ratings before closing.';
  const tab=document.getElementById('session-review-tab');
  tab.hidden=false;
  let pending;
  async function initialize(){
    const root=document.getElementById('batch-review-root');
    try{
      const response=await fetch('/batch-review/panel.html');
      if(!response.ok)throw Error('Session review is unavailable. Restart the local companion.');
      root.innerHTML=await response.text();
      const css=document.createElement('link');css.rel='stylesheet';css.href='/batch-review/review.css';document.head.append(css);
      await new Promise((resolve,reject)=>{const script=document.createElement('script');script.src='/batch-review/review.js';script.onload=resolve;script.onerror=reject;document.head.append(script)});
      if(!local)await new Promise((resolve,reject)=>{const script=document.createElement('script');script.src='/batch-review/browser.js';script.onload=resolve;script.onerror=reject;document.head.append(script)});
      await window.initBatchReview(root,'/api/batch-review',local?null:window.createBrowserBatchReview(root));
    }catch(e){root.textContent=e.message||'Could not load session review.';pending=null}
  }
  window.ensureSessionReview=()=>{if(!pending)pending=initialize()};
  tab.addEventListener('click',window.ensureSessionReview);
  if(!document.getElementById('session-review').hidden)window.ensureSessionReview();
})();
