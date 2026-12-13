// LOCAL ONLY benign-marker corpus. No network (jsdom resources off).
import fs from 'node:fs'; import vm from 'node:vm';
import { createRequire } from 'node:module'; import { pathToFileURL } from 'node:url';
const require = createRequire(import.meta.url);
const { JSDOM } = require('jsdom'); const DOMPurifyFactory = require('dompurify');
const REPO='/home/steady/bugbounty/automattic/01-recon/wp-calypso';
const dom = new JSDOM('<!doctype html><html><body></body></html>',{url:'https://wordpress.com/',runScripts:'outside-only'});
const {window}=dom; const DOMPurify=DOMPurifyFactory(window);
let jsdomErrors=0; const verrs=[];
// faithful makeEmbedsSafe (rule-content-make-embeds-safe.js) + iframe-is-allowed.js lists copied
const trustedNoSandbox=['spotify.com','kickstarter.com','soundcloud.com','embed.ted.com','player.twitch.tv'];
const allowedHosts=['youtube.com','youtube-nocookie.com','videopress.com','video.wordpress.com','vimeo.com','cloudup.com','soundcloud.com','8tracks.com','spotify.com','me.sh','bandcamp.com','kickstarter.com','facebook.com','embed.itunes.apple.com','nyt.com','google.com','mixcloud.com','players.brightcove.net','embed.ted.com','fast.wistia.net','player.twitch.tv','archive.org','codepen.io','www.audiomack.com','player.theplatform.com','embed.radiopublic.com','gfycat.com','scribd.com','megaphone.fm','icloud.com','read.amazon.com','loom.com','pca.st'];
const hostOf=s=>{try{return new URL(s).hostname.toLowerCase()}catch{return ''}};
const suffixHost=(h,list)=>list.some(x=>`.${h}`.endsWith('.'+x));
function makeEmbedsSafe(post,root){
  root.querySelectorAll('iframe').forEach(f=>{
    if(!((f.src??'').startsWith('http'))){f.parentNode?.removeChild(f);return;}
    f.removeAttribute('srcdoc'); f.src=f.src.replace(/^http:/,'https:');
    const h=hostOf(f.src);
    if(suffixHost(h,trustedNoSandbox)) f.removeAttribute('sandbox');
    else if(suffixHost(h,allowedHosts)) f.setAttribute('sandbox','allow-same-origin allow-scripts allow-popups');
    else f.setAttribute('sandbox','allow-scripts');
  });
  root.querySelectorAll('embed,object').forEach(e=>e.parentNode?.removeChild(e)); return post;
}
// faithful comment config: client/blocks/comments/sanitize-comment-html.ts:7-14 verbatim values
const CONFIG={ADD_TAGS:['iframe'],ADD_ATTR:['allowfullscreen','frameborder','target'],FORBID_TAGS:['style','form','input','button','select','textarea'],FORBID_ATTR:['style','id','name'],RETURN_DOM_FRAGMENT:true};
function commentPipeline(html,collect={}){
  const frag=DOMPurify.sanitize(html,CONFIG); if(!frag) return '';
  collect.snapshotPre=[...frag.querySelectorAll('iframe')].map(f=>f.outerHTML.slice(0,300));
  // template-content iframes invisible to qsa (hypothesis): record separately
  collect.templateIframes=[]; frag.querySelectorAll('template').forEach(t=>t.content.querySelectorAll('iframe,object,embed').forEach(f=>collect.templateIframes.push(f.outerHTML.slice(0,300))));
  makeEmbedsSafe(null,frag);
  const c=frag.ownerDocument.createElement('div'); c.append(frag); return c.innerHTML;
}
// live checker DOM: scripting ON (noscript parsed as text like browser), no resources
const live=new JSDOM('<!doctype html><html><body><div id=r></div></body></html>',{url:'https://wordpress.com/',runScripts:'dangerously',virtualConsole:new (require('jsdom').VirtualConsole)().on('jsdomError',e=>{jsdomErrors++; if(verrs.length<5)verrs.push(String(e.detail?.message||e.message).slice(0,200))})});
const ldoc=live.window.document;
const DANGER=new Set(['script','style','form','input','select','button','textarea','object','embed','applet','frame','frameset','base','meta','link','title','xmp','noembed','noframes','plaintext','keygen','isindex','template']);
const CLOB=new Set(['submit','elements','attributes','children','cookie','location','body','head','title','length','name','id','action','method','target','href','src','value','type','open','close','click','focus','blur','checkValidity','reportValidity','reset','requestSubmit']);
const URI_ATTRS=new Set(['href','src','xlink:href','poster','data','cite','formaction','action','ping','background','longdesc','dynsrc','lowsrc','usemap','code','codebase','archive','value']);
function check(html){
  const hits=new Set(); const root=ldoc.createElement('div'); root.innerHTML=html??'';
  const walk=(scope)=>scope.querySelectorAll('*').forEach(el=>{
    const tag=(el.tagName||'').toLowerCase(), local=(el.localName||'').toLowerCase();
    if(DANGER.has(local)) hits.add('dangerousTag:'+local);
    el.getAttributeNames().forEach(n=>{
      const v=(el.getAttribute(n)||'').replace(/[\u0000-\u0020]+/g,'').toLowerCase(); const ln=n.toLowerCase();
      if(/^on/.test(ln)) hits.add('onAttr:'+local+'@'+ln);
      if(URI_ATTRS.has(ln)&&/^(javascript|vbscript|data:text\/html)/.test(v)) hits.add('jsURI:'+local+'@'+ln);
      if((ln==='id'||ln==='name')&&CLOB.has(el.getAttribute(n))) hits.add('clobber:'+local+'['+ln+'='+el.getAttribute(n)+']');
      if(ln==='srcdoc') hits.add('srcdoc:'+local);
      if(ln==='style'&&/expression|javascript:/i.test(el.getAttribute(n)||'')) hits.add('styleURI:'+local);
    });
    // namespaced xlink:href / href on foreign elements
    try{ const x=el.getAttributeNS('http://www.w3.org/1999/xlink','href'); if(x&&/^\s*(javascript|vbscript|data:text)/i.test(x.replace(/[\u0000-\u0020]+/g,''))) hits.add('foreignXlinkJS:'+local); }catch{}
    if(local==='iframe'){
      if(!el.hasAttribute('sandbox')) hits.add('iframeNoSandbox');
      const s=el.getAttribute('src')||''; if(s&&!/^https?:\/\//i.test(s)) hits.add('iframeNonHttp:'+s.slice(0,40));
      if(el.hasAttribute('srcdoc')) hits.add('iframeSrcdoc');
    }
    if(['animate','set'].includes(local)){ const an=(el.getAttribute('attributeName')||'').toLowerCase(); if(an==='href'||an.endsWith(':href')) hits.add('animateHref:'+local); else if(/^on/.test(an)) hits.add('animateOn:'+local+'@'+an); }
    if(local==='template'&&el.content) walk(el.content);
  });
  walk(root);
  const again=ldoc.createElement('div'); again.innerHTML=root.innerHTML;
  if(again.innerHTML!==root.innerHTML) hits.add('reparseMutation');
  return [...hits];
}
// ---------- corpus ----------
const fxSrc=fs.readFileSync(REPO+'/client/lib/plugins/malformed-html-fixtures.js','utf8').replace('export default','module.exports =');
const sb={module:{exports:null}}; vm.runInNewContext(fxSrc,sb); const fixtures=sb.module.exports;
const M='MARKER'; // benign marker only
const gen={
 'G1-postDOMPurify-mutation-iframe-placement':[
  `<svg><iframe src="https://example.com" srcdoc="<p>${M}</p>"></iframe></svg>`,
  `<math><annotation-xml encoding="text/html"><iframe src="https://example.com" srcdoc="${M}"></iframe></annotation-xml></math>`,
  `<template><iframe src="https://example.com" srcdoc="${M}"></iframe></template>`,
  `<noscript><iframe src="https://example.com" srcdoc="${M}"></iframe></noscript>`,
  `<math><mtext><iframe src="https://example.com" srcdoc="${M}"></iframe></mtext></math>`,
  `<svg><foreignObject><iframe src="https://example.com" srcdoc="${M}"></iframe></foreignObject></svg>`,
  `<iframe src="https://example.com" srcdoc="${M}"></iframe>`,
  `<iframe src="javascript:${M}"></iframe>`,
  `<iframe src="http://open.spotify.com/embed/${M}"></iframe>`,
  `<iframe src="https://codepen.io/${M}"></iframe>`,
  `<iframe src="https://untrusted.example/${M}"></iframe>`,
  `<iframe src="/relative/${M}"></iframe>`,
  `<iframe src=" HTTP://example.com/${M}"></iframe>`,
  `<table><iframe src="https://example.com" srcdoc="${M}"></iframe></table>`,
  `<math><mi><iframe src="https://example.com" srcdoc="${M}"></iframe></mi></math>`,
  `<svg><template><iframe src="https://example.com" srcdoc="${M}"></iframe></template></svg>`,
  `<template><object data="https://example.com/${M}"></object></template>`,
  `<svg><object data="https://example.com/${M}"></object></svg>`,
 ],
 'G2-uri-svg-mathml-media':[
  `<svg><a xlink:href="javascript:${M}"><text>x</text></a></svg>`,
  `<svg><a href="javascript:${M}"><text>x</text></a></svg>`,
  `<svg><use href="javascript:${M}"></use></svg>`,
  `<svg><image href="data:text/html,${M}"></image></svg>`,
  `<svg><feImage href="javascript:${M}"></feImage></svg>`,
  `<svg><a href="https://example.com"><animate attributeName="href" values="javascript:${M}"></animate><text>x</text></a></svg>`,
  `<svg><a href="https://example.com"><set attributeName="href" to="javascript:${M}"></set><text>x</text></a></svg>`,
  `<svg><a href="https://example.com"><set attributeName="onmouseover" to="${M}"></set><text>x</text></a></svg>`,
  `<math><annotation-xml encoding="text/html"><a href="javascript:${M}">x</a></annotation-xml></math>`,
  `<a ping="javascript:${M}" href="https://example.com">x</a>`,
  `<video poster="javascript:${M}" src="https://example.com/v.mp4"></video>`,
  `<video><source src="javascript:${M}"></video>`,
  `<blockquote cite="javascript:${M}">x</blockquote>`,
  `<q cite="data:text/html,${M}">x</q>`,
  `<button formaction="javascript:${M}">x</button>`,
  `<img src="https://example.com/x.png" srcset="javascript:${M}">`,
  `<svg><script href="javascript:${M}"></script></svg>`,
  `<math href="javascript:${M}"><mi>x</mi></math>`,
 ],
 'G3-dom-clobbering':[
  `<a id="submit" href="https://example.com">x</a>`,
  `<img name="elements" src="https://example.com/x.png">`,
  `<svg><a id="submit" href="https://example.com"><text>x</text></a></svg>`,
  `<math><mi id="location">x</mi></math>`,
  `<template><a id="submit" href="https://example.com">x</a></template>`,
  `<a ID="submit" href="https://example.com">x</a>`,
  `<form name="submit"><input name="elements"></form>`,
  `<iframe name="cookie" src="https://example.com"></iframe>`,
  `<svg><foreignObject><a id="submit" href="https://example.com">x</a></foreignObject></svg>`,
  `<math><annotation-xml encoding="text/html"><img id="elements" src="https://example.com/x.png"></annotation-xml></math>`,
  `<a id="&#115;ubmit" href="https://example.com">x</a>`,
  `<div xml:id="submit">x</div>`,
 ],
 'G4-mutation-mxss':[
  `<noscript><p title="</noscript><img src=x onerror=${M}>">`,
  `<title><a title="</title><img src=x onerror=${M}>">`,
  `<textarea><a title="</textarea><img src=x onerror=${M}>">`,
  `<math><mtext><table><mglyph><style><!--</style><img title="</mglyph><img src=x onerror=${M}>">`,
  `<form><math><mtext></form><form><mglyph><style></math><img src=x onerror=${M}>`,
  `<svg><p><style><a id="</style><img src=x onerror=${M}>">`,
  `<table><math><style><a id="</math><img src=x onerror=${M}>">`,
  `<math><annotation-xml encoding="text/html"><style><img src=x onerror=${M}></style></annotation-xml></math>`,
  `<svg><animate onbegin="${M}"></animate><circle></circle></svg>`,
  `<isindex formaction="javascript:${M}">`,
  `<object><param name="${M}" value="x"></object>`,
  `<body><math><mtext><mglyph><style><!--</style><img title="</mglyph><img src=x onerror=${M}>">`,
 ],
};
function runSet(label,cases,isFixture){
  let pass=0; const perClass={}; const samples=[]; let snapDiv=0, snapSamples=[];
  cases.forEach((c,i)=>{
    const html=isFixture?c.payload:c; const title=isFixture?c.title:(label+'#'+i);
    const collect={}; let out=''; try{ out=commentPipeline(html,collect);}catch(e){ out=''; collect.err=String(e).slice(0,150);}
    const hits=check(out);
    // media-snapshot divergence: pre-makeEmbedsSafe iframe set vs final output
    const preUnsafe=(collect.snapshotPre||[]).filter(s=>/srcdoc=|src="http:|\bsrc="(?!https?:)/.test(s)&&!/sandbox=/.test(s));
    const snapHit = preUnsafe.length && !hits.some(h=>h.startsWith('iframe')||h.includes('srcdoc'));
    if((collect.snapshotPre||[]).join()!==out && preUnsafe.length){ snapDiv++; if(snapSamples.length<5) snapSamples.push({title,pre:collect.snapshotPre[0].slice(0,300),out:out.slice(0,300)}); }
    if(hits.length){ hits.forEach(h=>{const k=h.split(':')[0]; perClass[k]=(perClass[k]||0)+1;}); if(samples.length<50) samples.push({title,hits:hits.slice(0,4),out:String(out).slice(0,300),preIframe:(collect.snapshotPre||[])[0]?.slice(0,200),tmplIframes:(collect.templateIframes||[]).slice(0,1)}); }
    else pass++;
    if(collect.templateIframes?.length) hits.push('templateIframeSeen'); // already counted via template walk if present
  });
  return {label,total:cases.length,pass,fail:cases.length-pass,perClass,samples,snapDiv,snapSamples};
}
console.log('env node='+process.version+' jsdom='+require('jsdom/package.json').version+' dompurify='+JSON.parse(fs.readFileSync(new URL('./node_modules/dompurify/package.json',import.meta.url),'utf8')).version+' fixtures='+fixtures.length+' types='+fixtures.map(f=>typeof f).join(',').slice(0,120)+' titled='+fixtures.filter(f=>f&&f.title).length+' payloads='+fixtures.filter(f=>f&&f.payload).length);
const results=[];
results.push(runSet('fixtures-91-comments',fixtures,true));
for(const [k,v] of Object.entries(gen)) results.push(runSet(k,v,false));
for(const r of results) console.log(JSON.stringify({label:r.label,total:r.total,pass:r.pass,fail:r.fail,perClass:r.perClass,snapshotDivergentPreIframe:r.snapDiv}));
for(const r of results){ if(r.samples.length){ console.log('SAMPLES '+r.label); r.samples.forEach(s=>console.log(JSON.stringify(s))); } if(r.snapSamples.length){ console.log('SNAPSHOT-SAMPLES '+r.label); r.snapSamples.slice(0,2).forEach(s=>console.log(JSON.stringify(s))); } }
console.log('jsdomErrors(capped5)='+jsdomErrors+' '+JSON.stringify(verrs));
// ---- (b) post-normalizer plain-JS import attempts (same-file, no aliases resolved) ----
const files=['rule-content-remove-event-handlers.js','rule-content-remove-elements-by-selector.js','rule-content-make-links-safe.js','rule-content-make-embeds-safe.js','utils/safe-link.js','utils/iframe-is-allowed.js','rule-with-content-dom.js'];
for(const f of files){
  try{ const m=await import(pathToFileURL(REPO+'/client/lib/post-normalizer/'+f).href); console.log('IMPORT_OK '+f+' exports='+Object.keys(m).join(',')); }
  catch(e){ console.log('IMPORT_FAIL '+f+' :: '+String(e).split('\n').slice(0,3).join(' | ').slice(0,400)); }
}
// (b2) REAL imported removers only (scripting-off inert doc, no embeds/links/images/styles,
// no serializeSafely loop) -> partial-post metrics; gaps here are pipeline-subset, NOT findings.
try{
  const rm=(await import(pathToFileURL(REPO+'/client/lib/post-normalizer/rule-content-remove-elements-by-selector.js').href));
  const reh=(await import(pathToFileURL(REPO+'/client/lib/post-normalizer/rule-content-remove-event-handlers.js').href)).default;
  const inert=new JSDOM('<!doctype html><html><body></body></html>',{url:'https://wordpress.com/'});
  const idoc=inert.window.document;
  const runReal=(cases,isFx,label)=>{ let pass=0; const per={}; const samp=[];
    cases.forEach((c,i)=>{ const html=isFx?c.payload:c; const d=idoc.implementation.createHTMLDocument('p'); const div=d.createElement('div'); div.innerHTML=html;
      rm.default(null,div); reh(null,div); rm.removeNoscript(null,div); const out=div.innerHTML; const hits=check(out);
      if(hits.length){hits.forEach(h=>{const k=h.split(':')[0];per[k]=(per[k]||0)+1;}); if(samp.length<5)samp.push({title:isFx?c.title:label+'#'+i,hits:hits.slice(0,3),out:out.slice(0,300)});} else pass++; });
    console.log(JSON.stringify({label:'REAL-removers-partial-post',set:label,total:cases.length,pass,fail:cases.length-pass,perClass:per}));
    samp.forEach(s=>console.log('REAL-SAMPLE '+JSON.stringify(s))); };
  runReal(fixtures,true,'fixtures'); for(const [k,v] of Object.entries(gen)) runReal(v,false,k);
}catch(e){ console.log('REAL_REMOVERS_RUN_FAIL '+String(e).split('\n').slice(0,3).join(' | ').slice(0,400)); }
