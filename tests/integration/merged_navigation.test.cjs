const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('web/shared/modes.js','utf8');
function harness(pathname='/',search='',hash='',saved={}) {
  let nav = null, redirected = null;
  const fallback = {href:''};
  const note = {textContent:''};
  const body = {dataset:{}};
  const root = {prepend(value){nav=value;}};
  const location = {pathname,search,hash,replace(value){redirected=value;}};
  const document = {
    body,
    createElement(){return {innerHTML:'',setAttribute(){}};},
    getElementById(id){return id==='merged-analytics-link'?fallback:null;},
    querySelector(selector){return selector==='.shell'?root:selector==='.top small'?note:null;},
    querySelectorAll(){return [];},
  };
  vm.runInNewContext(source,{location,document,URLSearchParams,JSON,String,sessionStorage:{getItem(){return JSON.stringify(saved);}}});
  const links = nav ? [...nav.innerHTML.matchAll(/<a href="([^"]+)" data-section="([^"]+)"\s*([^>]*)><b>([^<]+)<\/b><span>([^<]+)<\/span><\/a>/g)].map(match=>({url:new URL(match[1].replaceAll('&amp;','&'),'http://127.0.0.1'),id:match[2],current:match[3].includes('aria-current'),number:match[4],label:match[5]})) : [];
  return {nav,links,body,redirected,fallback};
}

test('merged analytics has one tab and retains the selected date and source context',()=>{
  const page=harness('/','?mode=actual&source=demo&start=2026-10-23&end=2026-10-29&project=A%26B');
  assert.deepEqual(page.links.map(({number,label})=>[number,label]),[
    ['00','- Overall workflow'],['01','- task summary'],['02','task analytics'],['03','FBN dashboard'],
  ]);
  assert.deepEqual(page.links.filter(link=>link.current).map(link=>link.id),['analytics']);
  for(const {url} of page.links){
    assert.equal(url.searchParams.get('mode'),'actual');
    assert.equal(url.searchParams.get('source'),'demo');
    assert.equal(url.searchParams.get('start'),'2026-10-23');
    assert.equal(url.searchParams.get('end'),'2026-10-29');
    assert.equal(url.searchParams.get('project'),'A&B');
  }
  assert.equal(page.links[2].url.pathname,'/');
});

test('dashboard links retain the source-specific mode when opening analytics',()=>{
  for(const [source,mode] of [['personal','actual'],['enriched','synthetic'],['demo','synthetic']]){
    const page=harness('/observatory/01-task-atlas.html',`?source=${source}&start=2026-10-23`);
    assert.equal(page.links.find(link=>link.id==='analytics').url.searchParams.get('mode'),mode);
    assert.equal(page.links.find(link=>link.id==='analytics').url.searchParams.get('source'),source);
    assert.deepEqual(page.links.filter(link=>link.current).map(link=>link.number),['03']);
  }
  const explicit=harness('/observatory/index.html','?source=demo&mode=actual');
  assert.equal(explicit.links.find(link=>link.id==='analytics').url.searchParams.get('mode'),'actual');
});

test('saved date context is reused without propagating arbitrary saved modes',()=>{
  const page=harness('/workflow.html','','',{mode:'invalid',start:'2026-10-01',end:'2026-10-29'});
  assert.equal(page.links[2].url.searchParams.get('mode'),'actual');
  assert.equal(page.links[2].url.searchParams.get('start'),'2026-10-01');
  assert.equal(page.links[2].url.searchParams.get('end'),'2026-10-29');
});

test('legacy analytics routes replace history and preserve the full query and anchor',()=>{
  for(const path of ['/task-analytics.html','/task-analytics/index.html','/task-analytics/','/analytics.html']){
    const page=harness(path,'?mode=actual&source=demo&start=2026-10-23&end=2026-10-29&extra=kept','#status-heading');
    const destination=new URL(page.redirected,'http://127.0.0.1');
    assert.equal(destination.pathname,'/');
    assert.equal(destination.searchParams.get('configure'),null);
    assert.equal(destination.searchParams.get('mode'),'actual');
    assert.equal(destination.searchParams.get('source'),'demo');
    assert.equal(destination.searchParams.get('start'),'2026-10-23');
    assert.equal(destination.searchParams.get('end'),'2026-10-29');
    assert.equal(destination.searchParams.get('extra'),'kept');
    assert.equal(destination.hash,'#status-heading');
    assert.equal(page.fallback.href,page.redirected);
    assert.equal(page.nav,null);
  }
  assert.equal(new URL(harness('/task-analytics.html','?configure=0').redirected,'http://127.0.0.1').searchParams.get('configure'),'0');
});
