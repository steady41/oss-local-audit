// LOCAL jsdom simulation only. No prod requests, no real codes/tokens.
// Ported from oss-local 03-evidence/agent7/github_sim.mjs (agent7 notes:
// 02-notes/agent7-github-sim.md; prior analysis agent11/agent17 in the
// automattic notes). Only change on port: jsdom is imported from the npm
// package installed in CI (see ../.github/workflows/js-harnesses.yml);
// no absolute/local paths remain.
// Faithful replicas extracted from wp-calypso clone:
//   client/dashboard/sites/deployments/hooks/use-install-github.ts
//     openPopup L38-65, authorizeApp L73-85, onMessage L95-112
//   client/sites/deployments/utils/open-popup.ts L26-36 (legacy twin, identical handleMessage)
//   client/state/login/utils.jsx postLoginRequest L159-174 + stringifyBody L151-157
//   packages/api-core/src/hosting-github/mutators.ts saveGithubCredentials L4-14 (stubbed at fetch)
// Exchange is stubbed at window.fetch boundary; save path needs calypso store, so it is
// recorded as a stub call (token masked to length) rather than executed.
import { JSDOM } from 'jsdom';

const dom = new JSDOM('<!doctype html><title>victim</title>', {
  url: 'https://wordpress.com/sites',
  runScripts: 'dangerously',
  resources: 'usable',
});
const { window } = dom;

// ---- observation state (values masked to lengths in output) ----
let fetchCalls = [];
let saveCalls = [];
let tracks = [];

// ---- config stub (dummy values only; lengths recorded, values never printed) ----
const config = (k) => ({ wpcom_signup_id: 'DUMMY_CLIENT_ID', wpcom_signup_key: 'DUMMY_CLIENT_SECRET' })[k];

// ---- postLoginRequest replica (utils.jsx L159-174), fetch intercepted locally ----
function stringifyBody(bodyObj) {
  const body = Object.fromEntries(Object.entries(bodyObj ?? {}).map(([k, v]) => [k, v ?? '']));
  return new window.URLSearchParams(body).toString();
}
window.fetch = async (url, opts = {}) => {
  const params = new window.URLSearchParams(opts.body ?? '');
  fetchCalls.push({
    url: String(url),
    method: opts.method,
    credentials: opts.credentials,
    contentType: opts.headers?.['Content-Type'],
    bodyKeys: [...params.keys()],
    fieldLengths: Object.fromEntries([...params.entries()].map(([k, v]) => [k, String(v).length])),
    present: Object.fromEntries(['service', 'auth_code', 'state', 'client_id', 'client_secret'].map((k) => [k, params.has(k)])),
  });
  // canned success, dummy token only
  return { ok: true, json: async () => ({ data: { access_token: 'DUMMY_TOKEN' } }), text: async () => '' };
};
const postLoginRequest = async (action, bodyObj) => {
  const response = await window.fetch(`https://wordpress.com/wp-login.php?action=${action}`, {
    method: 'POST', credentials: 'include',
    headers: { Accept: 'application/json', 'Content-Type': 'application/x-www-form-urlencoded' },
    body: stringifyBody(bodyObj),
  });
  if (response.ok) return { body: await response.json() };
  throw new Error('HTTPError');
};

// ---- saveGithubCredentials stub (would POST wpcom/v2 /hosting/github/accounts) ----
const saveGithubCredentials = async ({ accessToken }) => { saveCalls.push({ accessTokenLength: String(accessToken).length, present: !!accessToken }); };

// ---- authorizeApp replica (use-install-github.ts L73-85) ----
const authorizeApp = async ({ code, state }) => {
  const response = await postLoginRequest('exchange-social-auth-code', {
    service: 'github', auth_code: code, state,
    client_id: config('wpcom_signup_id'), client_secret: config('wpcom_signup_key'),
  });
  if (response.body.data.access_token) await saveGithubCredentials({ accessToken: response.body.data.access_token });
};

// ---- fake popup ----
let popup;
const makePopup = () => {
  popup = { closed: false, location: '', locationSet: false, close() { this.closed = true; } };
  // setter side-effect is observed by polling location string after settle; keep plain prop.
  return popup;
};
window.open = () => makePopup();

// ---- openPopup replica (use-install-github.ts L38-65; legacy open-popup.ts identical) ----
const INSTALLATION_URL = 'https://public-api.wordpress.com/wpcom/v2/hosting/github/app-install';
const openPopup = ({ url, onMessage }) => {
  const popupLocal = window.open(url, undefined, 'popup=1,width=700,height=600');
  if (!popupLocal) return false;
  const handleMessage = (event) => {
    const { data } = event;               // NOTE: event.origin / event.source never read (faithful)
    if (!data || !popupLocal) return;
    onMessage(data, popupLocal);
  };
  window.addEventListener('message', handleMessage);
  const interval = window.setInterval(() => {
    if (!popupLocal || popupLocal.closed) { window.clearInterval(interval); window.removeEventListener('message', handleMessage); }
  }, 500);
  return true;
};

// ---- onMessage replica (use-install-github.ts L95-112, authorized branch) ----
const onMessage = async (data, popupLocal) => {
  if ('github-app-authorized' === data.type) {
    tracks.push('calypso_hosting_github_app_authorised_success');
    try {
      await authorizeApp({ code: data.code, state: data.state });
      popupLocal.location = INSTALLATION_URL;
    } catch {
      popupLocal.close();
      tracks.push('calypso_hosting_github_app_install_failed');
    }
  }
};
openPopup({ url: 'https://public-api.wordpress.com/wpcom/v2/hosting/github/app-authorize?ux_mode=popup', onMessage });

async function dispatchCase(name, data, origin) {
  fetchCalls = []; saveCalls = []; tracks = [];
  if (popup) popup.location = '';
  const ev = new window.MessageEvent('message', { data, origin, source: null });
  window.dispatchEvent(ev);
  await new Promise((r) => setTimeout(r, 40));
  return {
    case: name,
    dispatchedOrigin: origin,
    observedEventOrigin: ev.origin ?? null,
    dataKeys: data && typeof data === 'object' ? Object.keys(data) : null,
    forwardedToExchange: fetchCalls.length > 0,
    fetchCount: fetchCalls.length,
    exchange: fetchCalls[0] ?? null,
    saveGithubCredentialsCalled: saveCalls.length > 0,
    saveCalls,
    popupLocationSetToInstall: popup?.location === INSTALLATION_URL,
    popupClosed: popup?.closed ?? null,
    tracks: [...tracks],
  };
}

const results = [];
results.push(await dispatchCase(
  'a_evil_origin_valid_type_dummy_code_state',
  { type: 'github-app-authorized', code: 'DUMMY_CODE_A', state: 'DUMMY_STATE_A' },
  'http://evil.example',
));
results.push(await dispatchCase(
  'b_missing_type',
  { code: 'DUMMY_CODE_B', state: 'DUMMY_STATE_B' },
  'http://evil.example',
));
results.push(await dispatchCase(
  'c_correct_type_empty_code',
  { type: 'github-app-authorized', code: '', state: 'DUMMY_STATE_C' },
  'http://evil.example',
));

console.log(JSON.stringify({ windowOrigin: window.location.origin, verdict_client_forwards_unchecked_from_evil_origin: results[0].forwardedToExchange, results }, null, 2));
try { window.close(); } catch {}
process.exit(0);
