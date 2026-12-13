
// LOCAL PORT of packages/calypso-url/src/{url-type,url-parts,format,safe-image-url}.ts - logic transcribed verbatim, TS types/enum removed (no dist/ in clone; Node strip-types cannot handle enum).
export const URL_TYPE={ABSOLUTE:'ABSOLUTE',SCHEME_RELATIVE:'SCHEME_RELATIVE',PATH_ABSOLUTE:'PATH_ABSOLUTE',PATH_RELATIVE:'PATH_RELATIVE',INVALID:'INVALID'};
const BASE_HOST='__domain__.invalid'; const BASE_URL='http://'+BASE_HOST;
export function determineUrlType(url){
 if(!(url instanceof URL)&&typeof url!=='string')return URL_TYPE.INVALID;
 if(url==='')return URL_TYPE.PATH_RELATIVE;
 if(url instanceof URL)return URL_TYPE.ABSOLUTE;
 let parsed;
 try{parsed=new URL(url); if(parsed.protocol&&parsed.protocol!==':')return URL_TYPE.ABSOLUTE;}catch{}
 try{parsed=new URL(url,BASE_URL);}catch{return URL_TYPE.INVALID;}
 if(parsed.pathname==='')return URL_TYPE.INVALID;
 if(parsed.hostname!==BASE_HOST)return URL_TYPE.SCHEME_RELATIVE;
 return url.startsWith('/')?URL_TYPE.PATH_ABSOLUTE:URL_TYPE.PATH_RELATIVE;
}
const EMPTY_URL=Object.freeze({protocol:'',host:'',hostname:'',port:'',origin:'',pathname:'',hash:'',search:'',searchParams:new URLSearchParams(),username:'',password:''});
const KEYS=Object.keys(EMPTY_URL);
function pick(parsed,include=KEYS){const o={...EMPTY_URL,searchParams:new URLSearchParams(EMPTY_URL.searchParams)}; include.forEach(k=>{o[k]=k==='searchParams'?new URLSearchParams(parsed?.searchParams??[]):(parsed?.[k]??EMPTY_URL[k])}); return o;}
export function getUrlParts(url){
 const t=determineUrlType(url); if(t===URL_TYPE.INVALID)return {...EMPTY_URL,searchParams:new URLSearchParams()};
 const parsed=url instanceof URL?url:new URL(url,BASE_URL);
 if(t===URL_TYPE.ABSOLUTE)return pick(parsed);
 if(t===URL_TYPE.SCHEME_RELATIVE)return pick(parsed,KEYS.filter(i=>i!=='protocol'&&i!=='origin'));
 const pathParts=pick(parsed,['pathname','hash','search','searchParams']);
 if(t===URL_TYPE.PATH_RELATIVE)pathParts.pathname=String(url).split(/[?#]/,1)[0];
 return pathParts;
}
export function getUrlFromParts(parts){
 if(!parts?.protocol&&!parts?.origin)throw new Error('getUrlFromParts: protocol missing.');
 if(!parts.host&&!parts.hostname&&!parts.origin)throw new Error('getUrlFromParts: host missing.');
 const result=new URL(BASE_URL);
 if(parts.origin){try{const o=new URL(parts.origin);result.host=o.host;result.protocol=o.protocol;}catch{throw new Error('getUrlFromParts: invalid origin.');}}
 result.host=parts.host||result.host;
 if(parts.searchParams?.toString)result.search=parts.searchParams.toString();
 for(const part of KEYS){if(part!=='host'&&part!=='origin'&&part!=='searchParams'){const v=parts[part]; if(v&&v!==result[part])result[part]=v;}}
 return result;
}
export function format(url,urlType){
 let parsed,originalType;
 if(!(url instanceof URL)&&typeof url!=='string')throw new Error('`url` should be string or URL');
 if(url instanceof URL){parsed=url;originalType=URL_TYPE.ABSOLUTE;}
 else{originalType=determineUrlType(url); if(originalType===URL_TYPE.INVALID)throw new Error('Cannot format invalid'); if(originalType===URL_TYPE.PATH_RELATIVE)throw new Error('Cannot format path-relative'); parsed=new URL(url,'http://'+BASE_HOST+'/');}
 if(urlType===undefined)urlType=originalType;
 switch(urlType){
  case URL_TYPE.PATH_RELATIVE:throw new Error('Cannot format into path-relative');
  case URL_TYPE.PATH_ABSOLUTE:return parsed.href.replace(parsed.origin,'');
  case URL_TYPE.SCHEME_RELATIVE:if(originalType===URL_TYPE.PATH_ABSOLUTE)throw new Error('Cannot format path-absolute as scheme-relative');return parsed.href.replace(parsed.protocol,'');
  case URL_TYPE.ABSOLUTE:if(originalType!==URL_TYPE.ABSOLUTE)throw new Error('Cannot format partial as absolute');return parsed.href;
  default:throw new Error('Cannot format as '+urlType);
 }
}
function photonPort(url){ if(!url)return url; const clean=String(url).replace(/^https?:\/\//,'').replace(/^\/\//,''); return 'https://i0.wp.com/'+clean; }
const REGEX_EXEMPT=/^(\/(?!\/)|data:image\/[^;]+;)/;
const REGEXP_A8C=/^([-a-zA-Z0-9_]+\.)*(gravatar\.com|wordpress\.com|wp\.com|a8c\.com)$/;
const SIZE_PARAMS=['w','h','resize','fit','s'];
export function safeImageUrl(url){
 if(typeof url!=='string'||url.length<1)return null;
 if(REGEX_EXEMPT.test(url))return url;
 const parsedUrl=getUrlParts(url);
 if(REGEXP_A8C.test(parsedUrl.hostname)){parsedUrl.protocol='https';return getUrlFromParts(parsedUrl).toString();}
 if(parsedUrl.search&&(parsedUrl.host||parsedUrl.hostname||parsedUrl.origin)){
   SIZE_PARAMS.forEach(p=>parsedUrl.searchParams.delete(p));
   if(parsedUrl.searchParams.get('authuser')==='0')parsedUrl.searchParams.delete('authuser');
   if(Array.from(parsedUrl.searchParams).length)return null;
   parsedUrl.search='';
   if(!parsedUrl.protocol)parsedUrl.protocol='https';
   url=getUrlFromParts(parsedUrl).toString();
 }
 if(parsedUrl.pathname.endsWith('.svg')||parsedUrl.pathname.endsWith('.avif'))return null;
 return photonPort(url);
}
export function getCalypsoUrl(){throw new Error('getCalypsoUrl not ported (unused in post-normalizer chain)');}
export function isSameOrigin(){return false;} export function isAllowedOrigin(){return false;}
export function isAllowedRedirectUrl(){return false;} export function isCalypsoLiveHostname(){return false;}
