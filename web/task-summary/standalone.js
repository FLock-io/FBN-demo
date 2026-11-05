(async()=>{
  const root=document.getElementById('batch-review-root');
  const local=['127.0.0.1','localhost'].includes(location.hostname);
  const load=src=>new Promise((resolve,reject)=>{const script=document.createElement('script');script.src=src;script.onload=resolve;script.onerror=reject;document.head.append(script)});
  try{
    const response=await fetch('/batch-review/panel.html');
    if(!response.ok)throw Error('The summary review panel could not load.');
    root.innerHTML=await response.text();
    if(window.FBN_SNAPSHOT){
      await window.initBatchReview(root,'',window.createSnapshotBatchReview(root));
    }else if(local){
      await window.initBatchReview(root,'/api/batch-review');
    }else{
      await load('/batch-review/browser.js');
      await window.initBatchReview(root,'',window.createBrowserBatchReview(root));
    }
  }catch(error){root.innerHTML=`<p class="alert" role="alert">${String(error.message||error)}</p>`}
})();
