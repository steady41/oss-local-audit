// LOCAL ONLY. FULL Reader posts pipeline via vendored+patched post-normalizer (originals untouched).
import fs from 'node:fs'; import vm from 'node:vm';
import { createRequire } from 'node:module'; import { pathToFileURL } from 'node:url';
const require=createRequire(import.meta.url); const {JSDOM}=require('jsdom');
const REPO='/home/steady/bugbounty/automattic/01-recon/wp-calypso'; const V='/home/steady/bugbounty/automattic/03-evidence/agent3/fuzz-env/vendor/post-normalizer';
const inert=new JSDOM('<!doctype html><html><body></body></html>',{url:'https://example.com/2024/post/'});
globalThis.window=inert.window; globalThis.document=inert.window.document; globalThis.DOMParser=inert.window.DOMParser; globalThis.Element=inert.window.Element;
const imp=async(f)=>(await import(pathToFileURL(V+'/'+f).href)).default;
const named=async(f,n)=>(await import(pathToFileURL(V+'/'+f).href))[n];
// contentDomRules order verbatim from client/reader/data/post/normalization/index.js:131-148
const contentDomRules=[
 await imp('rule-content-convert-videopress-blocks.js'),
 await imp('rule-content-remove-styles.js'),
 await imp('rule-content-remove-elements-by-selector.js'),
 await imp('rule-content-remove-event-handlers.js'),
 (await imp('rule-content-make-images-safe.js'))(),
 await imp('rule-content-make-embeds-safe.js'),
 await named('rule-content-disable-autoplay.js','disableAutoPlayOnEmbeds'),
 await named('rule-content-disable-autoplay.js','disableAutoPlayOnMedia'),
 await imp('rule-content-detect-media.js'),
 await imp('rule-content-detect-polls.js'),
 await imp('rule-content-detect-surveys.js'),
 await named('rule-content-remove-elements-by-selector.js','removeNoscript'),
 await imp('rule-content-link-jetpack-carousels.js'),
 await imp('rule-add-image-wrapper-element.js'),
 await imp('rule-content-make-links-safe.js'),
];
const contentSanitizers=[contentDomRules[1],contentDomRules[2],contentDomRules[11],contentDomRules[3],contentDomRules[5],contentDomRules[14]];
const withContentDom=await imp('rule-with-content-dom.js');
const run=withContentDom(contentDomRules,contentSanitizers);
console.log('PIPELINE_OK rules='+contentDomRules.length+' sanitizers='+contentSanitizers.length);
// live checker (scripting ON, resources off), adapted from agent16 run.mjs check()
let jsdomErrors=0; const verrs=[];
const live=new JSDOM('<!doctype html><html><body><div id=r></div></body></html>',{url:'https://wordpress.com/',runScripts:'dangerously',virtualConsole:new (require('jsdom').VirtualConsole)().on('jsdomError',e=>{jsdomErrors++;if(verrs.length<5)verrs.push(String(e.detail?.message||e.message).slice(0,150))})});
const ldoc=live.window.document;
const DENY=new Set(['script','style','form','input','select','button','textarea','object','embed','applet','frame','frameset','base','meta','link']);
const INFO_TAGS=new Set(['template','title','svg','math','video','audio','source','noscript','xmp','plaintext']);
const CLOB=new Set(['submit','elements','attributes','children','cookie','location','body','head','title','length','name','id','action','method','target','href','src','value','type','open','close','click','focus','blur','reset']);
const URI_ATTRS=new Set(['href','src','poster','data','cite','formaction','action','ping','background','longdesc','code','codebase','value']);
function check(html){
 const hits=new Set(); const root=ldoc.createElement('div'); root.innerHTML=html??'';
 const walk=(scope)=>scope.querySelectorAll('*').forEach(el=>{
  const local=(el.localName||'').toLowerCase();
  if(DENY.has(local))hits.add('dangerousTag:'+local);
  if(INFO_TAGS.has(local))hits.add('infoTag:'+local);
  el.getAttributeNames().forEach(n=>{
   const raw=el.getAttribute(n)||''; const v=raw.replace(/[\u0000-\u0020]+/g,'').toLowerCase(); const ln=n.toLowerCase();
   if(/^on/.test(ln))hits.add('onAttr:'+local+'@'+ln+(el.closest('template')?'[inTemplate]':''));
   const nsHrefSpace = ln==='href';
   if((URI_ATTRS.has(ln)||nsHrefSpace)&&/^(javascript|vbscript|data:text\/html)/.test(v))hits.add('jsURI:'+local+'@'+ln);
   if((ln==='id'||ln==='name')&&CLOB.has(raw))hits.add('clobber:'+local+'['+ln+'='+raw+']');
   if(ln==='srcdoc')hits.add('srcdoc:'+local);
   if(ln==='style'&&/expression|url\s*\(\s*['"]?\s*(javascript|data:)/i.test(raw))hits.add('styleURI:'+local);
  });
  try{const x=el.getAttributeNS('http://www.w3.org/1999/xlink','href'); if(x&&/^\s*(javascript|vbscript|data:text)/i.test(x.replace(/[\u0000-\u0020]+/g,'')))hits.add('foreignXlinkJS:'+local);}catch{}
  if(local==='iframe'){ if(!el.hasAttribute('sandbox'))hits.add('iframeNoSandbox'); const s=el.getAttribute('src')||''; if(s&&!/^https?:\/\//i.test(s))hits.add('iframeNonHttp'); }
  if(['animate','set'].includes(local)){const an=(el.getAttribute('attributeName')||'').toLowerCase(); if(an==='href'||an.endsWith(':href'))hits.add('animateHref:'+local); else if(/^on/.test(an))hits.add('animateOn:'+local+'@'+an);}
  if(local==='template'&&el.content)walk(el.content);
 });
 walk(root);
 const again=ldoc.createElement('div'); again.innerHTML=root.innerHTML;
 if(again.innerHTML!==root.innerHTML)hits.add('reparseMutation');
 // iframe inside template.content not reachable via closest? template walk above already flags on*/srcdoc; also flag templateIframe
 try{root.querySelectorAll('template').forEach(t=>{if(t.content.querySelector('iframe'))hits.add('templateIframe');});}catch{}
 return [...hits];
}
const FAIL_PREFIXES=['dangerousTag:','onAttr:','jsURI:','foreignXlinkJS:','srcdoc:','iframeNoSandbox','iframeNonHttp','animateHref:','animateOn:','clobber:','reparseMutation','styleURI:','templateIframe'];
const isFail=h=>FAIL_PREFIXES.some(p=>h.startsWith(p));
function runCase(html){ const post=run({content:String(html),URL:'https://example.com/2024/post/'}); return post; }
function runSet(label,cases,isFx){
 let pass=0,crash=0; const per={}; const samples=[]; let snapStats=null;
 cases.forEach((c,i)=>{
  const html=isFx?c.payload:c; const title=isFx?(c.title||('fx#'+i)):(label+'#'+i);
  let post,out='';
  try{post=runCase(html); out=post.content||'';}catch(e){crash++; if(samples.length<3)samples.push({title,crash:String(e).slice(0,200)}); return;}
  const hits=check(out); const fails=hits.filter(isFail);
  hits.forEach(h=>{const k=h.split(':')[0].split('[')[0]; per[k]=(per[k]||0)+1;});
  if(label==='detectMedia'){ /* handled separately below */ }
  if(!fails.length)pass++; else if(samples.length<25)samples.push({title,fails:fails.slice(0,4),out:out.slice(0,300)});
 });
 console.log(JSON.stringify({set:label,total:cases.length,pass,fail:cases.length-pass-crash,crash,perClass:per}));
 samples.forEach(s=>console.log('SAMPLE '+JSON.stringify(s).slice(0,400)));
 return {pass,per,samples};
}
// fixtures
const fxSrc=fs.readFileSync(REPO+'/client/lib/plugins/malformed-html-fixtures.js','utf8').replace('export default','module.exports =');
const sb={module:{exports:null}}; vm.runInNewContext(fxSrc,sb); const fixtures=sb.module.exports;
console.log('fixtures='+fixtures.length+' payloads='+fixtures.filter(f=>f&&f.payload).length);
runSet('fixtures-postsFULL',fixtures,true);
const M='MARKER';
const genTemplate=[
 `<template><img src="https://example.com/x.png" onerror="${M}"></template>`,
 `<template><iframe src="https://example.com" srcdoc="${M}" onload="${M}"></iframe></template>`,
 `<svg><template><circle onload="${M}"></circle></template></svg>`,
 `<template><template><a href="javascript:${M}" onclick="${M}">x</a></template></template>`,
 `<math><annotation-xml encoding="text/html"><template><img src=x onerror="${M}"></template></annotation-xml></math>`,
 `<table><template><tr><td onmouseover="${M}">x</td></tr></template></table>`,
 `<template><svg><a href="javascript:${M}"><text>x</text></a></svg></template>`,
 `<div><template><form action="javascript:${M}"><input name="submit"></form></template></div>`,
];
runSet('gen-template',genTemplate,false);
const genURI=[
 `<svg><a xlink:href="javascript:${M}"><text>x</text></a></svg>`,
 `<svg><use href="javascript:${M}"></use></svg>`,
 `<svg><image href="data:text/html,${M}"></image></svg>`,
 `<svg><feImage href="javascript:${M}"></feImage></svg>`,
 `<math href="javascript:${M}"><mi>x</mi></math>`,
 `<svg><a href="https://example.com"><animate attributeName="href" values="javascript:${M}"></animate><text>x</text></a></svg>`,
 `<svg><a href="https://example.com"><set attributeName="onmouseover" to="${M}(${M})"></set><text>x</text></a></svg>`,
 `<video poster="javascript:${M}" src="https://example.com/v.mp4"></video>`,
 `<video><source src="javascript:${M}"></video>`,
 `<audio src="javascript:${M}"></audio>`,
 `<blockquote cite="javascript:${M}">x</blockquote>`,
 `<a ping="javascript:${M}" href="https://example.com">x</a>`,
 `<img src="https://example.com/x.png" srcset="javascript:${M}">`,
 `<svg><script href="javascript:${M}"></script></svg>`,
 `<math><annotation-xml encoding="text/html"><a href="javascript:${M}">x</a></annotation-xml></math>`,
 `<track src="javascript:${M}">`,
 `<object data="https://example.com/${M}"></object>`,
];
runSet('gen-svgmath-uri',genURI,false);
const genClobber=[
 `<a id="submit" href="https://example.com">x</a>`,
 `<img name="elements" src="https://example.com/x.png">`,
 `<svg><a id="submit" href="https://example.com"><text>x</text></a></svg>`,
 `<math><mi id="location">x</mi></math>`,
 `<template><a id="submit" href="https://example.com">x</a></template>`,
 `<a ID="cookie" href="https://example.com">x</a>`,
 `<img id="elements" name="submit" src="https://example.com/x.png">`,
 `<svg><foreignObject><a id="submit" href="https://example.com">x</a></foreignObject></svg>`,
 `<iframe name="cookie" src="https://example.com"></iframe>`,
 `<form name="submit"><input name="elements"></form>`,
];
runSet('gen-clobber',genClobber,false);
// detectMedia snapshot: check ONLY captured snapshot strings (content_embeds[].iframe) for on*/srcdoc/http/no-sandbox; also snapshot-vs-final divergence
const detectCases=[
 `<noscript><iframe src="https://www.youtube.com/embed/x" onload="${M}" srcdoc="<svg onload=${M}>"></iframe></noscript>`,
 `<noscript><p><iframe src="http://youtube.com/embed/x" onload="${M}"></iframe></p></noscript>`,
 `<template><iframe src="https://youtube.com/embed/x" onload="${M}" srcdoc="${M}"></iframe></template>`,
 `<svg><foreignObject><iframe src="https://www.youtube.com/embed/x" onload="${M}"></iframe></foreignObject></svg>`,
 `<math><annotation-xml encoding="text/html"><iframe src="https://www.youtube.com/embed/x" onload="${M}"></iframe></annotation-xml></math>`,
 `<iframe src="https://www.youtube.com/embed/x" onload="${M}" srcdoc="${M}"></iframe>`,
 `<iframe src="http://www.youtube.com/embed/x" onload="${M}"></iframe>`,
 `<table><iframe src="https://www.youtube.com/embed/x" onload="${M}"></iframe></table>`,
 `<svg><iframe src="https://www.youtube.com/embed/x" onload="${M}"></iframe></svg>`,
 `<noscript><img src="https://example.com/x.png" onerror="${M}"></noscript><iframe src="https://untrusted.example/${M}" onclick="${M}"></iframe>`,
];
let snapTotal=0,snapOn=0,snapSrcdoc=0,snapHttp=0,snapNoSandbox=0,snapAbsentFinal=0; const snapSamples=[];
detectCases.forEach((html,i)=>{
 let post; try{post=runCase(html);}catch(e){snapSamples.push({i,crash:String(e).slice(0,200)});return;}
 const embeds=post.content_embeds||[];
 if(!embeds.length){snapSamples.push({i,note:'no content_embeds snapshot',final:(post.content||'').slice(0,200)});return;}
 embeds.forEach(m=>{ const s=m.iframe||''; snapTotal++; const hasOn=/\son\w+\s*=/i.test(s); const hasSrcdoc=/srcdoc\s*=/i.test(s); const hasHttp=/src="http:/i.test(s); const noSb=!/\bsandbox\s*=/i.test(s);
   if(hasOn)snapOn++; if(hasSrcdoc)snapSrcdoc++; if(hasHttp)snapHttp++; if(noSb)snapNoSandbox++;
   const inFinal=(post.content||'').includes(s);
   if(!inFinal)snapAbsentFinal++;
   if(snapSamples.length<99)snapSamples.push({i,snapshot:s.slice(0,300),inFinal,finalHasIframe:/<iframe/i.test(post.content||'')});
 });
});
console.log(JSON.stringify({set:'gen-detectMedia-snapshot',cases:detectCases.length,snapshots:snapTotal,withOn:snapOn,withSrcdoc:snapSrcdoc,withHttpNonhttps:snapHttp,withNoSandbox:snapNoSandbox,snapshotNotVerbatimInFinal:snapAbsentFinal}));
snapSamples.forEach(s=>console.log('SNAP '+JSON.stringify(s).slice(0,450)));
console.log('jsdomErrors='+jsdomErrors+' '+JSON.stringify(verrs));
