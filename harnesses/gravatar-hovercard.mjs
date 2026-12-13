// LOCAL jsdom harness only. No prod requests, no real profiles/tokens.
// Gravatar Hovercards SDK rendering test (agent44 follow-up).
//
// SDK provenance / build (see gravatar/vendor/README.md):
//   Vendored verbatim TS sources from Automattic/gravatar clone
//   web/packages/hovercards/src (@gravatar-com/hovercards 0.17.0),
//   entry src/index.ts -> default Hovercards class in src/core.ts.
//   Static render API: Hovercards.createHovercard(profileData, options?)
//   (core.ts, ProfileData interface). Fetch API: new Hovercards(...).attach(el)
//   fetches https://api.gravatar.com/v3/profiles/{hash}?source=hovercard and
//   maps snake_case API fields to ProfileData (core.ts _showHovercard).
//   The TS entry needs a build: CI runs
//     npx -y esbuild@0.25.0 harnesses/gravatar/vendor/index.ts --bundle \
//       --format=esm --platform=browser \
//       --outfile=harnesses/gravatar/hovercards.bundle.mjs
//   before this harness. No DOMPurify needed: the SDK ships its own
//   sanitizer.ts (escHtml/escSafeUrl/escImgUrl).
//
// This harness exercises BOTH paths against stubbed fetch / direct calls:
//   - direct Hovercards.createHovercard(profileData) per-field cases, and
//   - one integrated fetch-path case (attach + mouseenter, fetch stubbed
//     to return a MOCK snake_case profile).
// Mock markers use ZZGA6. Asserts are recorded as booleans + capped
// snippets in JSON on stdout; exit 0 means "harness ran", not "safe".
// NOTE: core.ts captures `const dc = document` at module load, so the
// jsdom globals MUST be installed before importing the bundle. One jsdom
// window is therefore reused for all cases (cards removed between cases).
import { JSDOM } from 'jsdom';
import { existsSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

const cap = (v, n = 220) => String(v ?? '').slice(0, n);

const bundleUrl = new URL('./gravatar/hovercards.bundle.mjs', import.meta.url);
if (!existsSync(bundleUrl)) {
  console.log(JSON.stringify({
    harness: 'gravatar-hovercard',
    harnessError: 'hovercards.bundle.mjs missing; build it first with esbuild (see header / workflow)',
    expectedBundle: './gravatar/hovercards.bundle.mjs',
    verdict: { harness_ran: false },
  }, null, 2));
  process.exit(2);
}

const dom = new JSDOM('<!doctype html><title>host</title><body></body>', {
  url: 'https://example.com/host-page',
  runScripts: 'dangerously',
  resources: 'usable',
});
const { window } = dom;
const { document } = window;

// Install globals BEFORE importing the SDK bundle (dc = document at load).
globalThis.window = window;
globalThis.document = document;
globalThis.scrollX = window.scrollX;
globalThis.scrollY = window.scrollY;
globalThis.innerWidth = window.innerWidth;
globalThis.innerHeight = window.innerHeight;
let fetchHandler = async () => ({ status: 404, ok: false, json: async () => ({}) });
const fetchStub = async (...args) => fetchHandler(...args);
globalThis.fetch = fetchStub;
window.fetch = fetchStub;

let Hovercards;
try {
  const mod = await import(pathToFileURL(bundleUrl.pathname).href);
  Hovercards = mod.Hovercards || mod.default;
} catch (e) {
  console.log(JSON.stringify({
    harness: 'gravatar-hovercard',
    harnessError: `bundle import failed: ${cap(e?.stack || e, 600)}`,
    verdict: { harness_ran: false },
  }, null, 2));
  process.exit(2);
}
if (!Hovercards || typeof Hovercards.createHovercard !== 'function') {
  console.log(JSON.stringify({
    harness: 'gravatar-hovercard',
    harnessError: 'bundle did not export Hovercards with static createHovercard',
    exports: Hovercards ? Object.keys(Hovercards) : null,
    verdict: { harness_ran: false },
  }, null, 2));
  process.exit(2);
}

function schemeOf(hrefAttr) {
  if (!hrefAttr) return '';
  try { return new URL(hrefAttr, window.location.href).protocol; } catch { return 'unparseable'; }
}

function collect(card) {
  const anchors = [...card.querySelectorAll('a')].map((a) => ({
    hrefAttr: cap(a.getAttribute('href')),
    hrefProp: cap(a.href),
    scheme: schemeOf(a.getAttribute('href')),
    serviceName: a.getAttribute('data-service-name') ? cap(a.getAttribute('data-service-name')) : null,
    className: cap(a.className, 120),
    target: a.getAttribute('target'),
    rel: a.getAttribute('rel'),
    text: cap((a.textContent || '').replace(/\s+/g, ' ').trim(), 160),
    attrNames: [...a.attributes].map((x) => x.name),
    hasOnclick: a.hasAttribute('onclick'),
  }));
  const imgs = [...card.querySelectorAll('img')].map((im) => ({
    srcAttr: cap(im.getAttribute('src')),
    srcScheme: schemeOf(im.getAttribute('src')),
    alt: cap(im.getAttribute('alt'), 160),
    className: cap(im.className, 120),
    hasOnerror: im.hasAttribute('onerror'),
  }));
  const eventHandlerAttrs = [];
  for (const el of card.querySelectorAll('*')) {
    for (const at of el.attributes || []) {
      if (/^on/i.test(at.name)) eventHandlerAttrs.push(`${el.tagName.toLowerCase()}.${at.name}`);
    }
  }
  const drawerItems = [...card.querySelectorAll('.gravatar-hovercard__drawer-item')].map((li) => {
    const a = li.querySelector('a');
    return {
      label: cap((li.querySelector('.gravatar-hovercard__drawer-item-label')?.textContent || '').trim(), 160),
      text: cap((li.querySelector('.gravatar-hovercard__drawer-item-text')?.textContent || '').replace(/\s+/g, ' ').trim(), 200),
      anchorHrefAttr: a ? cap(a.getAttribute('href')) : null,
      anchorScheme: a ? schemeOf(a.getAttribute('href')) : null,
      anchored: !!a,
    };
  });
  const heading = card.querySelector('.gravatar-hovercard__name');
  const avatarImg = card.querySelector('img.gravatar-hovercard__avatar');
  const headerEl = card.querySelector('.gravatar-hovercard__header-image');
  const colorEl = card.querySelector('.gravatar-hovercard__profile-color');
  return {
    anchors,
    imgs,
    drawerItems,
    eventHandlerAttrs,
    anyJavascriptHref: anchors.some((a) => a.scheme === 'javascript:'),
    anyDataTextHtmlHref: anchors.some((a) => /^data:text\/html/i.test(a.hrefAttr || '')),
    anyJavascriptImgSrc: imgs.some((i) => i.srcScheme === 'javascript:'),
    headingText: heading ? cap(heading.textContent, 300) : null,
    avatarAlt: avatarImg ? cap(avatarImg.getAttribute('alt'), 300) : null,
    avatarSrcAttr: avatarImg ? cap(avatarImg.getAttribute('src')) : null,
    headerStyleBackground: headerEl ? cap(headerEl.style?.background || '') : null,
    profileColorStyleBackground: colorEl ? cap(colorEl.style?.background || '') : null,
    scriptElementCount: card.querySelectorAll('script').length,
    svgElementCount: card.querySelectorAll('svg').length,
    bElementTexts: [...card.querySelectorAll('b')].map((b) => cap(b.textContent, 120)),
    iElementTexts: [...card.querySelectorAll('i')].map((b) => cap(b.textContent, 120)),
    textSnippet: cap((card.textContent || '').replace(/\s+/g, ' ').trim(), 500),
    htmlSnippet: cap(card.innerHTML || '', 900),
  };
}

function baseProfile(over = {}) {
  return {
    hash: 'zzga6hashbase',
    avatarUrl: 'https://0.gravatar.com/avatar/zzga6base?size=128',
    profileUrl: 'https://gravatar.com/zzga6profile',
    displayName: 'ZZGA6 User',
    location: 'ZZGA6-LOC',
    description: 'ZZGA6-DESC',
    jobTitle: 'ZZGA6-JOB',
    company: 'ZZGA6-CO',
    headerImage: '',
    hideDefaultHeaderImage: false,
    backgroundColor: '',
    verifiedAccounts: [],
    contactInfo: {},
    payments: { links: [], crypto_wallets: [] },
    ...over,
  };
}

function renderDirect(profileData) {
  document.body.innerHTML = '';
  const card = Hovercards.createHovercard(profileData, {});
  document.body.appendChild(card);
  return card;
}

const cases = [];

// ---- Case 1: verified javascript: vs https control, hidden, slice(0,3) ----
{
  const card = renderDirect(baseProfile({
    hash: 'zzga6case1',
    verifiedAccounts: [
      { type: 'evilzz', label: 'ZZGA6-EVIL-LABEL', icon: 'https://example.com/icon-evil.svg', url: 'javascript:ZZGA6_VERIFIED_JS', isHidden: false },
      { type: 'github', label: 'GitHubControl', icon: 'https://example.com/icon-gh.svg', url: 'https://github.com/ZZGA6-HTTPS-CONTROL', isHidden: false },
      { type: 'hiddenpick', label: 'HiddenPick', icon: 'https://example.com/icon-hidden.svg', url: 'https://example.com/ZZGA6-HIDDEN', isHidden: true },
      { type: 'fourthpick', label: 'FourthPick', icon: 'https://example.com/icon-fourth.svg', url: 'https://example.com/ZZGA6-FOURTH', isHidden: false },
    ],
  }));
  const o = collect(card);
  cases.push({
    case: 'direct_verified_javascript_vs_https_control_hidden_slice',
    path: 'direct_createHovercard',
    observations: o,
    verdict: {
      verified_javascript_link_rendered: o.anchors.some((a) => a.serviceName === 'evilzz'),
      any_javascript_href: o.anyJavascriptHref,
      https_control_rendered: o.anchors.some((a) => (a.hrefAttr || '').includes('ZZGA6-HTTPS-CONTROL')),
      hidden_account_rendered: o.anchors.some((a) => (a.hrefAttr || '').includes('ZZGA6-HIDDEN')),
      fourth_beyond_slice3_rendered: o.anchors.some((a) => (a.hrefAttr || '').includes('ZZGA6-FOURTH')),
      gravatar_profile_link_rendered: o.anchors.some((a) => a.serviceName === 'gravatar'),
    },
  });
}

// ---- Case 2: verified attribute-breakout attempts + mixed-case javascript:// ----
{
  const card = renderDirect(baseProfile({
    hash: 'zzga6case2',
    verifiedAccounts: [
      { type: 'evilzz2', label: 'ZZGA6-EVIL2', icon: 'https://example.com/i.svg', url: 'JaVaScRiPt://ZZGA6_MIXED', isHidden: false },
      {
        type: 'x" data-x="ZZGA6_TYPE',
        label: 'ZZGA6" onclick="ZZGA6_LBL',
        icon: 'https://example.com/i.svg" onerror="ZZGA6_ICON',
        url: 'https://example.com/ZZGA6" onclick="ZZGA6_ONCLICK',
        isHidden: false,
      },
    ],
  }));
  const o = collect(card);
  const breakout = o.anchors.find((a) => (a.hrefAttr || '').includes('ZZGA6_ONCLICK'));
  cases.push({
    case: 'direct_verified_attr_breakout_and_mixedcase_js',
    path: 'direct_createHovercard',
    observations: o,
    verdict: {
      any_javascript_href: o.anyJavascriptHref,
      breakout_https_anchor_present: !!breakout,
      breakout_anchor_has_onclick_attr: breakout ? breakout.hasOnclick : null,
      breakout_anchor_attr_names: breakout ? breakout.attrNames : null,
      any_event_handler_attrs: o.eventHandlerAttrs,
      icon_img_has_onerror: o.imgs.some((i) => i.hasOnerror),
    },
  });
}

// ---- Case 3: displayName / description / location HTML markers ----
{
  const literalName = '<img src=x onerror="ZZGA6_ONERROR">ZZGA6-DISPLAY<b>ZZGA6-BTAG</b>';
  const literalDesc = 'ZZGA6-DESC<script>ZZGA6_SCRIPT</script>';
  const card = renderDirect(baseProfile({
    hash: 'zzga6case3',
    displayName: literalName,
    description: literalDesc,
    location: '<svg onload=ZZGA6_SVG>',
    jobTitle: '<u>ZZGA6-JOBHTML</u>',
    verifiedAccounts: [],
  }));
  const o = collect(card);
  const descEl = card.querySelector('.gravatar-hovercard__description');
  cases.push({
    case: 'direct_displayname_html_marker',
    path: 'direct_createHovercard',
    observations: { ...o, descriptionText: descEl ? cap(descEl.textContent, 300) : null },
    verdict: {
      heading_text_equals_literal_input: o.headingText === cap(literalName, 300),
      heading_contains_zzga6_display_text: (o.headingText || '').includes('ZZGA6-DISPLAY'),
      injected_img_from_displayname: o.imgs.some((i) => i.srcAttr === 'x'),
      injected_script_element_present: o.scriptElementCount > 0,
      injected_b_element_from_displayname: o.bElementTexts.some((t) => t.includes('ZZGA6-BTAG')),
      injected_svg_present: o.svgElementCount > 0,
      description_text_equals_literal_input: descEl ? descEl.textContent === literalDesc : null,
      any_event_handler_attrs: o.eventHandlerAttrs,
    },
  });
}

// ---- Case 4: payments links (javascript: colon vs slashes vs https) ----
{
  const card = renderDirect(baseProfile({
    hash: 'zzga6case4',
    payments: {
      links: [
        { label: 'ZZGA6-PAY-JS-COLON', url: 'javascript:ZZGA6_PAY_JS' },
        { label: 'ZZGA6-PAY-JS-COLON-PORT', url: 'javascript:1337/ZZGA6_PAY_PORT' },
        { label: 'ZZGA6-PAY-JS-SLASHES', url: 'javascript://ZZGA6_PAY_JS_SLASHES' },
        { label: 'ZZGA6-PAY-HTTPS', url: 'https://example.com/ZZGA6-PAY-HTTPS' },
        { label: '<b>ZZGA6-PAYLABEL-HTML</b>', url: 'https://example.com/ZZGA6-PAYLABEL' },
      ],
      crypto_wallets: [{ label: 'ZZGA6-CRYPTO', address: '0xZZGA6WALLET' }],
    },
  }));
  const o = collect(card);
  const itemFor = (labelSub) => o.drawerItems.find((d) => d.label.includes(labelSub));
  const anchorWithText = (sub) => o.anchors.find((a) => (a.text || '').includes(sub));
  cases.push({
    case: 'direct_payments_javascript_variants',
    path: 'direct_createHovercard',
    observations: o,
    verdict: {
      any_javascript_href: o.anyJavascriptHref,
      // javascript:ZZGA6_PAY_JS -> withScheme prepends https:// -> URL parse
      // throws (ZZGA6_PAY_JS is an invalid port) -> escSafeUrl '' -> text-only.
      pay_js_colon_zzga6_anchored: !!itemFor('ZZGA6-PAY-JS-COLON')?.anchored,
      pay_js_colon_zzga6_text_present: (itemFor('ZZGA6-PAY-JS-COLON')?.text || '').includes('ZZGA6_PAY_JS'),
      // javascript:1337/ZZGA6_PAY_PORT -> https://javascript:1337/ZZGA6_PAY_PORT parses -> anchored https: link.
      pay_js_colon_port_anchored: !!itemFor('ZZGA6-PAY-JS-COLON-PORT')?.anchored,
      pay_js_colon_port_href_attr: cap(itemFor('ZZGA6-PAY-JS-COLON-PORT')?.anchorHrefAttr || ''),
      pay_js_colon_port_href_scheme: itemFor('ZZGA6-PAY-JS-COLON-PORT')?.anchorScheme || null,
      pay_js_slashes_anchored: !!itemFor('ZZGA6-PAY-JS-SLASHES')?.anchored,
      pay_js_slashes_text_present: (o.textSnippet || '') !== '' && JSON.stringify(o.drawerItems).includes('ZZGA6_PAY_JS_SLASHES'),
      pay_https_anchored: !!itemFor('ZZGA6-PAY-HTTPS')?.anchored,
      pay_label_html_b_injected: o.bElementTexts.some((t) => t.includes('ZZGA6-PAYLABEL-HTML')),
      crypto_wallet_text_present: JSON.stringify(o.drawerItems).includes('0xZZGA6WALLET'),
    },
  });
}

// ---- Case 5: contact_info (email mailto params, contact_form, calendar, phones) ----
{
  const card = renderDirect(baseProfile({
    hash: 'zzga6case5',
    contactInfo: {
      email: 'user@example.com?subject=ZZGA6_SUBJ&cc=attackerZZGA6@example.com',
      contact_form: 'javascript:1337/ZZGA6_CONTACT_PORT',
      calendar: 'javascript://ZZGA6_CAL_JS',
      calendly: 'https://example.com/ZZGA6-CALENDLY-HTTPS',
      home_phone: '<b>ZZGA6-PHONE</b>',
      cell_phone: '123ZZGA6',
    },
  }));
  const o = collect(card);
  const byLabel = (s) => o.drawerItems.find((d) => d.label.toLowerCase().includes(s.toLowerCase()));
  cases.push({
    case: 'direct_contact_info_javascript_and_mailto',
    path: 'direct_createHovercard',
    observations: o,
    verdict: {
      any_javascript_href: o.anyJavascriptHref,
      email_href_attr: cap(byLabel('Email')?.anchorHrefAttr || '', 300),
      email_href_scheme: byLabel('Email')?.anchorScheme || null,
      email_param_injection_in_href: /subject=ZZGA6_SUBJ/.test(byLabel('Email')?.anchorHrefAttr || '') && /cc=attackerZZGA6/.test(byLabel('Email')?.anchorHrefAttr || ''),
      contact_form_js_colon_port_anchored: !!byLabel('Contact Form')?.anchored,
      contact_form_href_attr: cap(byLabel('Contact Form')?.anchorHrefAttr || ''),
      contact_form_href_scheme: byLabel('Contact Form')?.anchorScheme || null,
      calendar_js_slashes_anchored: !!byLabel('Calendar')?.anchored,
      calendar_text_present: JSON.stringify(o.drawerItems).includes('ZZGA6_CAL_JS'),
      calendly_https_anchored: !!byLabel('calendly')?.anchored,
      phone_html_b_injected: o.bElementTexts.some((t) => t.includes('ZZGA6-PHONE')),
    },
  });
}

// ---- Case 6: profile_url / avatar_url javascript:, header/background CSSOM ----
{
  const card = renderDirect(baseProfile({
    hash: 'zzga6case6',
    profileUrl: 'javascript:ZZGA6_PROFILE',
    avatarUrl: 'javascript:ZZGA6_AVATAR',
    headerImage: 'url(javascript:ZZGA6_HEADER) ZZGA6HDR',
    backgroundColor: 'red; ZZGA6_BG; background-image:url(https://example.com/ZZGA6BG)',
  }));
  const o = collect(card);
  const profileAnchors = o.anchors.filter((a) => /profile|avatar-link|personal-info/.test(a.className || ''));
  cases.push({
    case: 'direct_profile_avatar_javascript_and_cssom_fields',
    path: 'direct_createHovercard',
    observations: o,
    verdict: {
      any_javascript_href: o.anyJavascriptHref,
      any_javascript_img_src: o.anyJavascriptImgSrc,
      profile_anchor_count: profileAnchors.length,
      all_profile_href_attrs_empty: profileAnchors.length > 0 && profileAnchors.every((a) => !(a.hrefAttr || '').trim()),
      profile_href_attrs: profileAnchors.map((a) => a.hrefAttr),
      avatar_src_attr: o.avatarSrcAttr,
      header_style_background_after_cssom: o.headerStyleBackground,
      profile_color_style_background_after_cssom: o.profileColorStyleBackground,
    },
  });
}

// ---- Case 7: https / data: img controls ----
{
  const card = renderDirect(baseProfile({
    hash: 'zzga6case7',
    avatarUrl: 'data:image/svg+xml,ZZGA6-SVGDATA',
    profileUrl: 'https://gravatar.com/ZZGA6-PROFILE-HTTPS',
    verifiedAccounts: [
      { type: 'okzz', label: 'ZZGA6-OKLBL', icon: 'data:image/svg+xml,ZZGA6-ICONDATA', url: 'https://example.com/ZZGA6-OK', isHidden: false },
    ],
  }));
  const o = collect(card);
  cases.push({
    case: 'direct_img_data_and_profile_https_controls',
    path: 'direct_createHovercard',
    observations: o,
    verdict: {
      any_javascript_href: o.anyJavascriptHref,
      avatar_src_scheme: o.imgs.find((i) => (i.className || '').includes('avatar'))?.srcScheme || null,
      avatar_src_attr_prefix: cap(o.avatarSrcAttr || '', 80),
      verified_icon_src_scheme: o.imgs.find((i) => (i.alt || '').includes('ZZGA6-OKLBL'))?.srcScheme || null,
      profile_https_href_present: o.anchors.some((a) => (a.hrefAttr || '').includes('ZZGA6-PROFILE-HTTPS')),
      profile_href_has_utm_source: o.anchors.some((a) => (a.hrefAttr || '').includes('utm_source=hovercard')),
    },
  });
}

// ---- Case 8: integrated FETCH path (attach + mouseenter, stubbed fetch) ----
{
  const hash = 'fetchzzga6hash';
  const mockApiProfile = {
    hash,
    avatar_url: 'https://0.gravatar.com/avatar/fetchzzga6?size=128',
    profile_url: 'https://gravatar.com/ZZGA6-FETCH-PROFILE',
    display_name: '<i>ZZGA6-FETCH-NAME</i>',
    location: 'ZZGA6-LOC',
    description: 'ZZGA6-FETCH-DESC',
    job_title: 'ZZGA6-JOB',
    company: 'ZZGA6-CO',
    header_image: '',
    hide_default_header_image: false,
    background_color: '',
    verified_accounts: [
      { service_type: 'evilzz', service_label: 'ZZGA6-FETCH-EVIL', service_icon: 'https://example.com/evil.svg', url: 'javascript:ZZGA6_FETCH_JS', is_hidden: false },
      { service_type: 'github', service_label: 'ZZGA6-FETCH-HTTPS', service_icon: 'https://example.com/gh.svg', url: 'https://example.com/ZZGA6-FETCH-HTTPS', is_hidden: false },
    ],
    contact_info: {
      email: 'fetchzzga6@example.com',
      contact_form: 'javascript://ZZGA6_FETCH_CONTACT',
      calendar: 'https://example.com/ZZGA6-FETCH-CAL',
      home_phone: 'ZZGA6-PHONE',
    },
    payments: {
      links: [{ label: 'ZZGA6-FETCH-PAY', url: 'javascript:1337/ZZGA6_FETCH_PAY' }],
      crypto_wallets: [{ label: 'ZZGA6-FETCH-CRYPTO', address: '0xZZGA6FETCH' }],
    },
  };
  const fetchCalls = [];
  fetchHandler = async (url) => {
    fetchCalls.push(String(url));
    return { status: 200, ok: true, json: async () => JSON.parse(JSON.stringify(mockApiProfile)) };
  };
  document.body.innerHTML = `<img id="zzga6-avatar" src="https://gravatar.com/avatar/${hash}" alt="ZZGA6">`;
  let renderedCard = null;
  let fetchError = null;
  let hc = null;
  let o = null;
  try {
    hc = new Hovercards({ delayToShow: 10, delayToHide: 10 });
    hc.attach(document.body);
    const img = document.getElementById('zzga6-avatar');
    img.dispatchEvent(new window.MouseEvent('mouseenter', { bubbles: true }));
    for (let i = 0; i < 80 && !renderedCard; i++) {
      await new Promise((r) => setTimeout(r, 25));
      const el = document.getElementById(`gravatar-hovercard-${hash}-0`);
      // HTTPS marker lives in an href/alt attribute, not textContent: check innerHTML.
      if (el && !el.classList.contains('gravatar-hovercard--skeleton') && (el.innerHTML || '').includes('ZZGA6-FETCH-HTTPS')) {
        renderedCard = el;
      }
    }
    if (renderedCard) o = collect(renderedCard);
  } catch (e) {
    fetchError = cap(e?.stack || e, 600);
  } finally {
    try { hc?.detach(); } catch {}
  }
  cases.push({
    case: 'fetch_integrated_mock_profile',
    path: 'fetch_attach_mouseenter',
    observations: {
      fetchCalls: fetchCalls.map((u) => cap(u, 300)),
      fetchError,
      ...(o || { anchors: [], imgs: [], drawerItems: [], anyJavascriptHref: null }),
      bodyHtmlSnippet: cap(document.body.innerHTML || '', 600),
    },
    verdict: {
      fetch_called: fetchCalls.length > 0,
      fetch_url_is_gravatar_api: fetchCalls.some((u) => u.includes('api.gravatar.com/v3/profiles/') && u.includes(hash)),
      fetch_url_has_source_hovercard: fetchCalls.some((u) => u.includes('source=hovercard')),
      rendered_nonskeleton_card: !!renderedCard,
      any_javascript_href: o ? o.anyJavascriptHref : null,
      verified_javascript_link_rendered: o ? o.anchors.some((a) => a.serviceName === 'evilzz') : null,
      https_control_rendered: o ? o.anchors.some((a) => (a.hrefAttr || '').includes('ZZGA6-FETCH-HTTPS')) : null,
      displayname_i_element_injected: o ? o.iElementTexts.some((t) => t.includes('ZZGA6-FETCH-NAME')) : null,
      heading_text_literal_contains_marker: o ? (o.headingText || '').includes('ZZGA6-FETCH-NAME') : null,
      payments_js_colon_href_scheme: o ? (o.anchors.find((a) => (a.text || '').includes('ZZGA6_FETCH_PAY'))?.scheme || null) : null,
      contact_js_slashes_anchored: o ? !!o.drawerItems.find((d) => d.label.includes('Contact Form'))?.anchored : null,
      calendar_https_anchored: o ? !!o.drawerItems.find((d) => d.label.includes('Calendar'))?.anchored : null,
    },
  });
}

const byCase = Object.fromEntries(cases.map((c) => [c.case, c.verdict]));
const verdict = {
  harness_ran: true,
  any_javascript_href_in_any_case: cases.some((c) => c.verdict.any_javascript_href === true),
  verified_javascript_link_rendered_direct: byCase.direct_verified_javascript_vs_https_control_hidden_slice?.verified_javascript_link_rendered ?? null,
  https_control_rendered_direct: byCase.direct_verified_javascript_vs_https_control_hidden_slice?.https_control_rendered ?? null,
  displayname_html_element_injected: byCase.direct_displayname_html_marker
    ? (byCase.direct_displayname_html_marker.injected_img_from_displayname || byCase.direct_displayname_html_marker.injected_b_element_from_displayname || byCase.direct_displayname_html_marker.injected_script_element_present)
    : null,
  payments_any_javascript_href: byCase.direct_payments_javascript_variants?.any_javascript_href ?? null,
  payments_js_colon_zzga6_anchored: byCase.direct_payments_javascript_variants?.pay_js_colon_zzga6_anchored ?? null,
  payments_js_colon_port_href_scheme: byCase.direct_payments_javascript_variants?.pay_js_colon_port_href_scheme ?? null,
  contact_any_javascript_href: byCase.direct_contact_info_javascript_and_mailto?.any_javascript_href ?? null,
  email_mailto_param_injection_present_in_href: byCase.direct_contact_info_javascript_and_mailto?.email_param_injection_in_href ?? null,
  fetch_path_rendered: byCase.fetch_integrated_mock_profile?.rendered_nonskeleton_card ?? null,
  fetch_path_any_javascript_href: byCase.fetch_integrated_mock_profile?.any_javascript_href ?? null,
};

// Await the stdout flush callback before exit: console.log + process.exit()
// truncates this >64KiB JSON on a pipe (CI round 1, exactly 65536 B), and a
// synchronous writeSync throws EAGAIN on GitHub's non-blocking pipe (round 2).
// The workflow also redirects stdout to a regular file (no tee) as a belt.
await new Promise((resolve, reject) => {
  process.stdout.write(JSON.stringify({
  harness: 'gravatar-hovercard',
  note: 'Local jsdom only; fetch stubbed; markers ZZGA6; exit 0 = harness ran, verdicts are in JSON.',
  sdk: {
    entry: 'Hovercards.createHovercard (static) and new Hovercards().attach() fetch path',
    bundle: 'harnesses/gravatar/hovercards.bundle.mjs (built by esbuild from vendored TS in harnesses/gravatar/vendor/)',
    vendorProvenance: 'Automattic/gravatar web/packages/hovercards/src @gravatar-com/hovercards 0.17.0, clone commit f814ff0532486994b1184cabfe117b8eb1d270c6; see vendor/README.md',
  },
  windowOrigin: window.location.origin,
  cases,
  verdict,
}, null, 2) + '\n', (err) => (err ? reject(err) : resolve()));
});

try { window.close(); } catch {}
process.exit(0);
