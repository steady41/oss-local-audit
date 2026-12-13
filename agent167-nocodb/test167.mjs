// Agent167 C1 runtime check: legacy :galleryViewId routes skip UI-ACL visibility gate.
// Adapted from upstream rest-test pattern (signup users, create base/table/view, invite roles, set visibility-rules).
// Prints booleans/status only (no tokens/passwords/bodies).
const BASE = process.env.NC_BASE_URL || 'http://127.0.0.1:8080';
const PW = 'Password123.';
let fails = 0;
function log(name, status, extra='') { console.log(`${name} status=${status} ${extra}`); }
async function req(method, path, token, body) {
  const res = await fetch(BASE+path, { method, headers: { 'Content-Type':'application/json', ...(token?{'xc-auth':token}:{}) }, body: body?JSON.stringify(body):undefined });
  const text = await res.text(); let json=null; try{ json=JSON.parse(text);}catch{}
  return {status:res.status, json, text};
}
function need(cond, name, status) { console.log(`${name} ok=${!!cond} status=${status}`); if(!cond) fails++; }
async function signup(email) {
  const r = await req('POST','/api/v2/auth/user/signup',null,{email,password:PW});
  const tok = r.json?.token;
  console.log(`signup ${email.split('@')[0]} status=${r.status} hasToken=${!!tok}`);
  if(!tok) fails++;
  return tok;
}
const ownerTok = await signup('owner167@example.com');
const viewerTok0 = await signup('viewer167@example.com');
const editorTok0 = await signup('editor167@example.com');
if (fails) { console.log('VERDICT blocked stage=signup'); process.exit(2); }

// base
let r = await req('POST','/api/v2/meta/bases',ownerTok,{title:'Base167'});
const baseId = r.json?.id; log('create_base', r.status, `hasId=${!!baseId}`); need(baseId,'base_created',r.status);
if(!baseId) { console.log('VERDICT blocked stage=create_base'); process.exit(2); }

// table
r = await req('POST',`/api/v2/meta/bases/${baseId}/tables`,ownerTok,{title:'T167',columns:[
  {title:'Id',column_name:'id',uidt:'ID',pk:true,ai:true,system:true},
  {title:'Title',column_name:'title',uidt:'SingleLineText'},
]});
const tableId = r.json?.id || r.json?.model?.id; log('create_table', r.status, `hasId=${!!tableId}`);
need(tableId,'table_created',r.status);
if(!tableId) { console.log('VERDICT blocked stage=create_table'); process.exit(2); }

// default grid view id via table get
r = await req('GET',`/api/v2/meta/tables/${tableId}`,ownerTok);
const views = r.json?.views || [];
const gridViewId = views.find(v=>v.type===3||v.type==='3')?.id || views[0]?.id;
log('get_table_owner', r.status, `views=${views.length} hasGrid=${!!gridViewId}`);

// gallery view
r = await req('POST',`/api/v2/meta/tables/${tableId}/galleries`,ownerTok,{title:'Gallery167',type:2});
const galleryId = r.json?.id; log('create_gallery', r.status, `hasId=${!!galleryId} type=${r.json?.type}`);
need(galleryId,'gallery_created',r.status);
if(!galleryId) { console.log('VERDICT blocked stage=create_gallery'); process.exit(2); }

// record as owner (control payload exists)
r = await req('POST',`/api/v2/tables/${tableId}/records`,ownerTok,{Title:'hello167'});
log('insert_record_owner', r.status);

// invite viewer + editor (existing users -> explicit base roles)
r = await req('POST',`/api/v2/meta/bases/${baseId}/users`,ownerTok,{email:'viewer167@example.com',roles:'viewer'});
log('invite_viewer', r.status);
r = await req('POST',`/api/v2/meta/bases/${baseId}/users`,ownerTok,{email:'editor167@example.com',roles:'editor'});
log('invite_editor', r.status);

// UI-ACL: disable ALL views (grid+gallery) for viewer and editor
const rules = [];
if(gridViewId) rules.push({id:gridViewId, disabled:{viewer:true,editor:true}});
rules.push({id:galleryId, disabled:{viewer:true,editor:true}});
r = await req('POST',`/api/v2/meta/bases/${baseId}/visibility-rules`,ownerTok,rules);
log('set_visibility_rules', r.status);
r = await req('GET',`/api/v2/meta/bases/${baseId}/visibility-rules`,ownerTok);
const ruleStr = JSON.stringify(r.json||{});
console.log(`get_visibility_rules status=${r.status} viewerDisabled=${ruleStr.includes('"viewer"')} editorDisabled=${ruleStr.includes('"editor"')}`);

// fresh tokens (roles resolved per-request, but be safe)
const viewerTok = (await req('POST','/api/v2/auth/user/signin',null,{email:'viewer167@example.com',password:PW})).json?.token || viewerTok0;
const editorTok = (await req('POST','/api/v2/auth/user/signin',null,{email:'editor167@example.com',password:PW})).json?.token || editorTok0;
console.log(`resignin viewerHas=${!!viewerTok} editorHas=${!!editorTok}`);

// CONTROL owner GET gallery
r = await req('GET',`/api/v2/meta/galleries/${galleryId}`,ownerTok);
const ownerGallery200 = r.status===200;
console.log(`owner_get_gallery status=${r.status} hasTitle=${!!(r.json?.title||r.json?.gallery?.title)} titleIsGallery=${(r.json?.title||'')==='Gallery167'}`);

// CONTROL data route as viewer: gate works there (all views disabled) -> expect 403/404
r = await req('GET',`/api/v2/tables/${tableId}/records`,viewerTok);
const controlBlocked = (r.status===403||r.status===404);
console.log(`control_viewer_data_records status=${r.status} blocked=${controlBlocked} listed=${r.status===200}`);

// TEST viewer GET gallery meta
r = await req('GET',`/api/v2/meta/galleries/${galleryId}`,viewerTok);
const vTitle = r.json?.title || r.json?.gallery?.title || '';
const viewerGallery200 = r.status===200;
const viewerGalleryLeaksMeta = viewerGallery200 && (vTitle==='Gallery167' || !!r.json?.fk_model_id || !!r.json?.id);
console.log(`viewer_get_gallery status=${r.status} ok200=${viewerGallery200} leaksMeta=${viewerGalleryLeaksMeta} hasTitle=${!!vTitle} secureBlocked=${r.status===403||r.status===404}`);

// TEST editor PATCH gallery (other-view/all-views disabled for editor)
r = await req('PATCH',`/api/v2/meta/galleries/${galleryId}`,editorTok,{meta:{marker167:true}});
const editorPatch200 = r.status===200;
console.log(`editor_patch_gallery status=${r.status} ok200=${editorPatch200} secureBlocked=${r.status===403||r.status===404}`);

// verify persistence as owner
let persisted=false;
if(editorPatch200){
  const v = await req('GET',`/api/v2/meta/galleries/${galleryId}`,ownerTok);
  persisted = JSON.stringify(v.json||{}).includes('marker167');
  console.log(`owner_verify_patch status=${v.status} markerPersisted=${persisted}`);
} else {
  console.log(`owner_verify_patch markerPersisted=false`);
}

const confirmed = viewerGalleryLeaksMeta && editorPatch200;
const secure = (r.status===403||r.status===404);
console.log(`RESULT viewerGallery200=${viewerGallery200} viewerGalleryLeaksMeta=${viewerGalleryLeaksMeta} editorPatch200=${editorPatch200} editorPatchPersisted=${persisted} controlDataBlocked=${controlBlocked} ownerGallery200=${ownerGallery200}`);
console.log(`VERDICT ${fails? 'blocked' : (confirmed? 'confirmed' : 'refuted')} stage=done setupFails=${fails}`);
