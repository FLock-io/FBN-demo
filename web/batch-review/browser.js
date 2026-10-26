"use strict";
// Files stay in browser memory. No summary contents are sent to a server.
window.createBrowserBatchReview = function(root) {
  let records=new Map(), result={schema:'fbn-batch-review-1',reviews:{}}, folder='', downloaded=true;
  const input=document.createElement('input');input.type='file';input.multiple=true;input.setAttribute('webkitdirectory','');input.hidden=true;root.append(input);
  const pick=()=>input.click();
  const read=async file=>{if(file.size>64*1024*1024)throw Error('Summary exceeds the 64 MB limit: '+file.name);return file.text()};
  const metadata=()=>({batch_id:'browser',folder,output:'Download review results to keep your ratings.',files:[...records.keys()].sort(),result});
  const adapter={
    pick,
    async request(path,options){
      const route=path.split('?')[0],body=options?.body?JSON.parse(options.body):{};
      if(route==='/api/config')return {token:'browser',default_folder:'Choose a local summary folder'};
      if(route==='/api/batch'||route==='/api/open-folder'){if(!records.size)throw Error('Choose a local folder to begin. Files remain on this device.');return metadata()}
      if(route.startsWith('/api/document/')){const record=records.get(decodeURIComponent(route.slice('/api/document/'.length)));if(!record)throw Error('Summary not found');return record}
      if(route==='/api/review'){
        const record=records.get(body.file);if(!record||record.sha256!==body.source_sha256)throw Error('Reload the summary before reviewing.');
        if(typeof body.will_use!=='boolean'||!['positive','neutral','negative'].includes(body.happy_with_work)||!Number.isInteger(body.worked_score)||body.worked_score<1||body.worked_score>5)throw Error('Answer all three review questions.');
        const now=new Date().toISOString();result.reviews[body.file]={will_use:body.will_use,happy_with_work:body.happy_with_work,worked_score:body.worked_score,source_sha256:record.sha256,summary_id:record.document.summary_id,revision:record.document.revision,reviewed_at:now};result.updated_at=now;downloaded=false;return result;
      }
      throw Error('Choose a folder using the folder picker.');
    },
    attach(install){
      root.querySelector('#folder-input').readOnly=true;
      root.querySelector('#browse').textContent='Choose local folder…';root.querySelector('#browse').onclick=pick;
      root.querySelector('#load-folder').textContent='Choose folder';root.querySelector('#folder-form').onsubmit=e=>{e.preventDefault();pick()};
      root.querySelector('#folder-status').textContent='Browser-only review. Download results before closing; select the folder again to resume from a saved review file.';
      root.querySelector('#outputpath').textContent='Download review results to keep your ratings.';
      root.querySelector('#export').addEventListener('click',()=>{downloaded=true});
      input.onchange=async()=>{
        const status=root.querySelector('#folder-status');
        if(!downloaded&&!confirm('There are ratings not yet downloaded. Switch folders anyway?'))return;
        try{
          const next=new Map();let imported=null;const files=Array.from(input.files||[]);if(!files.length)return;
          const selected=files[0].webkitRelativePath.split('/')[0];
          for(const file of files){if(file.webkitRelativePath.split('/').length!==2||!file.name.endsWith('.json'))continue;
            const text=await read(file);let doc;try{doc=JSON.parse(text)}catch(_){continue}
            if(file.name==='batch-review-result.json'){if(doc.schema!=='fbn-batch-review-1'||!doc.reviews||Array.isArray(doc.reviews))throw Error('Invalid existing review file.');imported=doc;continue}
            if(!['fbn-session-summary-1','fbn-task-summary-1'].includes(doc?.schema))continue;
            const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(text));
            next.set(file.name,{document:doc,sha256:Array.from(new Uint8Array(bytes),x=>x.toString(16).padStart(2,'0')).join('')});
          }
          if(!next.size)throw Error('No supported summary files in this folder.');
          records=next;folder=selected;result=imported||{schema:'fbn-batch-review-1',batch_folder:selected,reviews:{}};downloaded=true;
          await install(metadata());status.textContent=`${records.size} sessions loaded locally. Download results before closing.`;
        }catch(e){status.textContent=e.message}finally{input.value=''}
      };
      window.addEventListener('beforeunload',e=>{if(!downloaded){e.preventDefault();e.returnValue=''}});
    }
  };
  return adapter;
};
