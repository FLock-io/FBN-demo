/* Enabled only in the built hosted copy; the local collector remains unchanged. */
(() => {
  window.FBN_HOSTED = true;
  const key='fbn-hosted-demo-state-v1', nativeFetch=window.fetch.bind(window);
  let memory={}, queue=Promise.resolve();
  const query=new URLSearchParams(location.search);
  query.set('mode','synthetic');
  if(query.get('source')==='personal')query.set('source','demo');
  history.replaceState(null,'',location.pathname+'?'+query+location.hash);
  function readState(){try{return JSON.parse(localStorage.getItem(key)||'{}');}catch(_){return memory;}}
  window.fetch=(input,options={})=>{
    const url=new URL(typeof input==='string'?input:input.url,location.href);
    if(url.origin!==location.origin||!url.pathname.startsWith('/api/')||url.pathname==='/api/demo')return nativeFetch(input,options);
    const perform=async()=>{
      const method=(options.method||'GET').toUpperCase();
      const response=await nativeFetch('/api/demo',{
        method:'POST',headers:{'Content-Type':'application/json'},signal:options.signal,
        body:JSON.stringify({path:url.pathname+url.search,method,body:options.body?JSON.parse(options.body):null,state:readState()})
      });
      const result=await response.json();
      if(response.ok&&result.state){memory=result.state;try{localStorage.setItem(key,JSON.stringify(memory));}catch(_){}}
      return new Response(JSON.stringify(response.ok?result.data:result),{status:response.status,headers:{'Content-Type':'application/json'}});
    };
    const pending=queue.then(perform);queue=pending.catch(()=>{});return pending;
  };
  document.addEventListener('DOMContentLoaded',()=>{
    const root=document.querySelector('.shell');
    const banner=document.createElement('section');banner.className='hosted-demo-banner';
    banner.innerHTML='<div><strong>Hosted demo · fictional data</strong><span>Explore all four sections. Demo enrichment is saved in this browser; live usage capture runs in the local app.</span></div><button type="button">Reset demo edits</button>';
    banner.querySelector('button').onclick=()=>{try{localStorage.removeItem(key);}catch(_){}memory={};location.reload();};
    root?.prepend(banner);
    const mode=document.querySelector('#mode');if(mode){mode.innerHTML='<option value="synthetic">Synthetic demonstration</option>';mode.value='synthetic';}
    document.querySelector('#dashboard-source option[value="personal"]')?.remove();
  });
  document.addEventListener('click',async event=>{
    const link=event.target.closest('a[href]');if(!link)return;
    const url=new URL(link.href,location.href);
    if(url.origin!==location.origin||url.pathname!=='/api/export')return;
    event.preventDefault();
    try{
      const response=await window.fetch(url.href),result=await response.json();
      if(!response.ok)throw Error(result.error||'Export unavailable');
      const blobUrl=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));
      const download=document.createElement('a');download.href=blobUrl;download.download='fbn-demo-summary.json';download.click();URL.revokeObjectURL(blobUrl);
    }catch(error){const notice=document.querySelector('#notice');if(notice)notice.textContent=error.message;}
  });
})();
