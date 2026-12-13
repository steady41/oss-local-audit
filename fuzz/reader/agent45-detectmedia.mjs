// LOCAL ONLY benign-marker test. No network (jsdom resources off).
// Faithful copies: makeEmbedsSafe+iframeIsAllowed lists/logic (calypso-url getUrlParts ~ URL hostname),
// detectMedia/detectEmbed/getAutoplayIframe (getEmbedMetadata stubbed to youtube/vimeo/videopress/pocketcasts host match).
// Real imported: removeStyles, removeElementsBySelector(+removeNoscript), removeEventHandlers (no alias imports in those files).
import fs from 'node:fs'; import {createRequire} from 'node:module'; import {pathToFileURL} from 'node:url';
const require=createRequire(import.meta.url); const {JSDOM}=require('jsdom');
const REPO='/home/steady/bugbounty/automattic/01-recon/wp-calypso/client/lib/post-normalizer/';
const win=(new JSDOM('<!doctype html><html><body></body></html>',{url:'https://wordpress.com/'})).window;
global.Element=win.Element; global.Node=win.Node;
const removeStyles=(await import(pathToFileURL(REPO+'rule-content-remove-styles.js').href)).default;
const remElsMod=await import(pathToFileURL(REPO+'rule-content-remove-elements-by-selector.js').href);
const removeEventHandlers=(await import(pathToFileURL(REPO+'rule-content-remove-event-handlers.js').href)).default;
const allowedHosts=['youtube.com','youtube-nocookie.com','videopress.com','video.wordpress.com','vimeo.com','cloudup.com','soundcloud.com','8tracks.com','spotify.com','me.sh','bandcamp.com','kickstarter.com','facebook.com','embed.itunes.apple.com','nyt.com','google.com','mixcloud.com','players.brightcove.net','embed.ted.com','fast.wistia.net','player.twitch.tv','archive.org','codepen.io','www.audiomack.com','player.theplatform.com','embed.radiopublic.com','gfycat.com','scribd.com','megaphone.fm','icloud.com','read.amazon.com','loom.com','pca.st'];
const trustedNoSandbox=['spotify.com','kickstarter.com','soundcloud.com','embed.ted.com','player.twitch.tv'];
const hostOf=s=>{try{return new URL(s, 'https://wordpress.com/').hostname.toLowerCase()}catch{return ''}};
const suffix=(h,list)=>list.some(x=>`.${h}`.endsWith('.'+x));
const iframeIsAllowed=f=>suffix(hostOf(f.src||''),allowedHosts);
function makeEmbedsSafe(post,root){
  root.querySelectorAll('iframe').forEach(f=>{
    if(!((f.src??'').startsWith('http'))){f.parentNode?.removeChild(f);return;}
    f.removeAttribute('srcdoc'); f.src=f.src.replace(/^http:/,'https:');
    const h=hostOf(f.src);
    if(suffix(h,trustedNoSandbox)) f.removeAttribute('sandbox');
    else if(suffix(h,allowedHosts)) f.setAttribute('sandbox','allow-same-origin allow-scripts allow-popups');
    else f.setAttribute('sandbox','allow-scripts');
  });
  root.querySelectorAll('embed,object').forEach(e=>e.parentNode?.removeChild(e)); return post;
}
function getEmbedMetadata(src){ const h=hostOf(src||'');
  if(suffix(h,['youtube.com','youtube-nocookie.com']))return{service:'youtube'};
  if(suffix(h,['vimeo.com']))return{service:'vimeo'};
  if(suffix(h,['videopress.com','video.wordpress.com']))return{service:'videopress'};
  if(suffix(h,['pca.st']))return{service:'pocketcasts'};
  return null; }
function getAutoplay(iframe){ const KNOWN=['youtube','vimeo','videopress','pocketcasts']; const m=getEmbedMetadata(iframe.src);
  if(m&&KNOWN.includes(m.service)){ const c=iframe.cloneNode(); c.src+=(c.src.includes('?')?'&autoplay=1':'?autoplay=1');
    const allow=(c.allow||'').split(/\s*;\s*/g); allow.push('autoplay'); c.setAttribute('allow',allow.filter(s=>s.length).join('; ')); return c.outerHTML; } return null; }
function detectEmbed(f){ if(!iframeIsAllowed(f))return false;
  return {type:null,src:f.src,iframe:f.outerHTML,width:Number(f.width),height:Number(f.height),mediaType:'video',autoplayIframe:getAutoplay(f)}; }
function detectMedia(post,dom){ const media=dom.querySelectorAll('img[src], iframe');
  const cm=Array.from(media).map(el=> el.nodeName.toLowerCase()==='iframe'?detectEmbed(el):
    (el.getAttribute('src')?{src:el.getAttribute('src'),mediaType:'image'}:false));
  post.content_media=cm.filter(Boolean); post.content_embeds=post.content_media.filter(m=>m.mediaType==='video');
  post.content_images=post.content_media.filter(m=>m.mediaType==='image'); return post; }
// featured-video sink verbatim: DOMParser firstElementChild, remove style, outerHTML -> dangerouslySetInnerHTML
function sink(html){ if(!html) return null; const p=new win.DOMParser().parseFromString(html,'text/html');
  const el=p.body.firstElementChild; el?.removeAttribute('style'); return {tag:el?.tagName, attrs:el?el.getAttributeNames():[], html:(el?.outerHTML||'').slice(0,220)}; }
function summarize(snapHtml){ if(!snapHtml) return null; const d=win.document.createElement('div'); d.innerHTML=snapHtml;
  const el=d.firstElementChild; if(!el) return {empty:true};
  const attrs={}; for(const n of el.getAttributeNames()) attrs[n]=(el.getAttribute(n)||'').slice(0,60);
  return {tag:el.tagName,attrs,hasOn:/^on/.test('')}; }
const inert=()=>new win.DOMParser().parseFromString('<!DOCTYPE html>','text/html');
function runCase(label,html){
  const doc=inert(); doc.body.innerHTML=html; const dom=doc.body; const post={content:html};
  // pipeline order per normalization/index.js contentDomRules (pre-detectMedia subset; skipped: convertVideoPressBlocks, makeImagesSafe(img-only), disableAutoPlay*)
  removeStyles(post,dom); remElsMod.default(post,dom); removeEventHandlers(post,dom); makeEmbedsSafe(post,dom);
  detectMedia(post,dom);
  const emb=post.content_embeds[0]||null, img=(post.content_images||[])[0]||null;
  const canonVideo=emb&&emb.autoplayIframe; // pickCanonicalMedia isCandidateForFeature(video)=media.autoplayIframe
  const out={label, nEmbeds:post.content_embeds.length, nImages:post.content_images.length,
    snapshot: emb?{srcHost:hostOf(emb.src),sandbox:(summarize(emb.iframe)?.attrs?.sandbox??null),hasSrcdoc:!!summarize(emb.iframe)?.attrs?.srcdoc,
      attrs:Object.keys(summarize(emb.iframe)?.attrs||{}),id:summarize(emb.iframe)?.attrs?.id||null,name:summarize(emb.iframe)?.attrs?.name||null,
      src:(summarize(emb.iframe)?.attrs?.src||'').slice(0,80)}:null,
    autoplayPresent:!!canonVideo, isCanonicalCandidate:!!canonVideo,
    imgSrc: img?String(img.src).slice(0,60):null,
    domAfter: dom.innerHTML.slice(0,200),
    sinkIframe: emb?sink(emb.iframe):null, sinkAutoplay: emb?.autoplayIframe?sink(emb.autoplayIframe):null};
  out.snapshotAttrsDetail = emb? summarize(emb.iframe)?.attrs : null;
  console.log(JSON.stringify(out)); return out; }
const M='MARKER';
const cases=[
 ['a1-yt-clean-onload-style-srcdoc-idname',`<span class="embed-youtube"><iframe src="https://www.youtube.com/embed/${M}" width="560" height="315" sandbox="allow-same-origin" onload="${M}" style="position:fixed;top:0" srcdoc="<p>${M}</p>" id="cookie" name="location" allow="camera"></iframe></span>`],
 ['a2-yt-http',`<iframe src="http://www.youtube.com/embed/${M}" width="560" height="315"></iframe>`],
 ['a3-yt-suffix-evil',`<iframe src="https://youtube.com.evil.example/embed/${M}" width="560" height="315"></iframe>`],
 ['a4-yt-lookalike',`<iframe src="https://notyoutube.com/embed/${M}" width="560" height="315"></iframe>`],
 ['a5-sub-yt',`<iframe src="https://sub.youtube.com/embed/${M}" width="560" height="315"></iframe>`],
 ['a6-spotify-nosandbox',`<iframe src="https://open.spotify.com/embed/${M}" sandbox="allow-scripts" width="300" height="80"></iframe>`],
 ['a7-untrusted',`<iframe src="https://untrusted.example/embed/${M}" width="560" height="315" onload="${M}"></iframe>`],
 ['a8-js-scheme',`<iframe src="javascript:${M}" width="560" height="315"></iframe>`],
 ['a9-data-html',`<iframe src="data:text/html,${M}" width="560" height="315"></iframe>`],
 ['a10-relative',`<iframe src="/embed/${M}" width="560" height="315"></iframe>`],
 ['a11-protocol-relative-yt',`<iframe src="//www.youtube.com/embed/${M}" width="560" height="315"></iframe>`],
 ['a12-yt-backslash-at',`<iframe src="https://www.youtube.com\\@evil.example/${M}" width="560" height="315"></iframe>`],
 ['a13-yt-tab-in-scheme',`<iframe src="java\tscript:${M}" width="560" height="315"></iframe>`],
 ['b1-video-poster-js',`<video poster="javascript:${M}" src="https://example.com/v.mp4" width="560" height="315"></video>`],
 ['b2-video-source-js',`<video width="560" height="315"><source src="javascript:${M}"></video>`],
 ['b3-video-yt-iframe-fallback-img',`<video poster="https://example.com/p.jpg"><source src="https://example.com/v.mp4"></video><img src="https://example.com/i.jpg" width="800" height="600">`],
 ['c1-object-embed',`<object data="https://www.youtube.com/embed/${M}" width="560" height="315"></object><embed src="https://www.youtube.com/embed/${M}">`],
 ['c2-object-plus-yt-iframe',`<object data="https://example.com/${M}"></object><iframe src="https://www.youtube.com/embed/${M}" width="560" height="315"></iframe>`],
 ['m1-svg-iframe',`<svg><iframe src="https://www.youtube.com/embed/${M}" srcdoc="<p>${M}</p>" onload="${M}"></iframe></svg>`],
 ['m2-math-iframe',`<math><annotation-xml encoding="text/html"><iframe src="https://www.youtube.com/embed/${M}" srcdoc="${M}"></iframe></annotation-xml></math>`],
 ['m3-template-iframe',`<template><iframe src="https://www.youtube.com/embed/${M}" srcdoc="${M}"></iframe></template>`],
 ['m4-noscript-iframe',`<noscript><iframe src="https://www.youtube.com/embed/${M}" srcdoc="${M}" onload="${M}"></iframe></noscript>`],
 ['m5-svg-foreignObject-iframe',`<svg><foreignObject><iframe src="https://www.youtube.com/embed/${M}" srcdoc="${M}"></iframe></foreignObject></svg>`],
 ['m6-table-iframe',`<table><iframe src="https://www.youtube.com/embed/${M}" srcdoc="${M}"></iframe></table>`],
 ['x1-yt-extra-attrs',`<iframe src="https://www.youtube.com/embed/${M}" width="560" height="315" referrerpolicy="no-referrer" loading="lazy" formaction="javascript:${M}" ping="https://example.com/${M}" data-x="${M}"></iframe>`],
 ['x2-img-js-src-onerror',`<img src="javascript:${M}" onerror="${M}" width="800" height="600">`],
 ['x3-yt-srcdoc-only-no-src',`<iframe srcdoc="<p>${M}</p>" width="560" height="315"></iframe>`],
 ['x4-vimeo-nosandbox-color',`<iframe src="https://player.vimeo.com/video/${M}" width="560" height="315" style="width:1px" onmouseover="${M}"></iframe>`],
];
cases.forEach(([l,h])=>{ try{runCase(l,h)}catch(e){console.log(JSON.stringify({label:l,error:String(e).slice(0,200)}))} });
console.log('DONE');
