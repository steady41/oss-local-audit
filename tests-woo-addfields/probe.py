#!/usr/bin/env python3
"""IL2-WOO-ADDFIELDS-CI probe: reproduce agent42/agent50 Woo additional-field
verdicts dynamically inside the throwaway CI install (ZZIL markers).

Surfaces (local verdict -> CI assertion):
  1. Classic [woocommerce_checkout] shortcode, guest POST (agent42):
     Blocks-registered _wc_* keys are NOT persisted to orders; legacy
     billing_zztestfield/shipping_zztestfield bridge keys persist
     wc_clean-stripped (tags gone, quote-breakout text verbatim).
  2. Store API (wc/store/v1) guest cart/update-customer + checkout
     (agent50): wp_kses([]) strips tags; stored order meta clean text.
  3. My-Account edit-address POST (agent50): Blocks keys persist
     wc_clean-stripped clean text; legacy keys ignored; edit-form
     re-render is &quot;-escaped (no live onmouseover attribute).
  4. Admin order render over HTTP (agent42 control): real classic/Store
     orders show NO raw markers; a raw-_wc_*-meta control order shows
     billing escaped vs shipping raw wp_kses_post HTML (counts only).

Env (CI-generated, env-only; never written to results.json):
  IL2_ADMIN_PASS, IL2_CUST_PASS. The Store API Cart-Token is recorded as
  length only; nonces/cookies are never recorded. Results contain counts
  and ZZIL marker values only -- no HTML pages, no snippets, no secrets.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar

BASE = os.environ.get("IL2_BASE", "http://127.0.0.1:8793").rstrip("/")
WP_DIR = os.environ.get("WP_DIR", "")
OUT = os.environ.get("IL2_OUT", os.path.join(os.getcwd(), "tests-woo-addfields-out"))
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ADMIN_PASS = os.environ.get("IL2_ADMIN_PASS", "")
CUST_PASS = os.environ.get("IL2_CUST_PASS", "")
FIELD_ID = "localtest/zztestfield"
WCB_KEY = f"_wc_billing/{FIELD_ID}"
WCS_KEY = f"_wc_shipping/{FIELD_ID}"

# Markers (agent42 classic split + agent50 combined tag/quote variant, ZZIJ->ZZIL)
O1_BILL = "ZZIL<b>B</b>"
O1_SHIP = 'ZZIL<a href="https://example.com/ZZIL">L</a>'
O2_MARK = 'ZZIL" onmouseover="x'
COMBINED_BILL = 'ZZIL<b>B</b>" onmouseover="x'
COMBINED_SHIP = 'ZZIL<a href="https://example.com/ZZIL">L</a>" onmouseover="x'
CLEAN_BILL = 'ZZILB" onmouseover="x'
CLEAN_SHIP = 'ZZILL" onmouseover="x'

R = {"meta": {}, "steps": {}, "checks": [], "stored": {}, "admin_counts": {}}
LINES = []


def line(s):
    LINES.append(s)
    print(s, flush=True)


def check(name, cond, detail=""):
    ok = bool(cond)
    R["checks"].append({"name": name, "pass": ok, "detail": str(detail)[:300]})
    line(f"{'PASS' if ok else 'FAIL'} {name} {detail}".rstrip())
    return ok


def wp(*args, timeout=180):
    wpbin = shutil.which("wp") or os.path.join(OUT, "bin", "wp")
    cmd = [wpbin, f"--path={WP_DIR}", "--allow-root"] + list(args)
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def wp_json_file(name, *args):
    rc, out, err = wp("eval-file", os.path.join(SCRIPT_DIR, name), *args)
    dec = json.JSONDecoder()
    for i, ch in enumerate(out):
        if ch != "{":
            continue
        try:
            obj, _end = dec.raw_decode(out[i:])
        except Exception:
            continue
        if isinstance(obj, dict) and ("meta" in obj or "user_meta" in obj or "id" in obj):
            return rc, obj, err[-300:]
    return rc, None, f"no JSON object in wp output tail: {(err or out)[-400:]}"


def counts(text):
    """Counts only (redacted): raw vs escaped ZZIL marker contexts."""
    if not text:
        return {"present": False, "n_zzil": 0}
    return {
        "present": "ZZIL" in text,
        "n_zzil": text.count("ZZIL"),
        "raw_b_zzil": text.count("<b>ZZIL"),
        "raw_link_zzil": text.count('<a href="https://example.com/ZZIL"'),
        "raw_b_ctrlb": text.count("<b>CTRLB"),
        "esc_zzil_b": text.count("ZZIL&lt;b&gt;"),
        "esc_ctrlb": text.count("ZZIL&lt;b&gt;CTRLB"),
        "raw_ctrls_link": text.count('<a href="https://example.com/ZZIL">CTRLS</a>'),
        "esc_ctrls_link": text.count("ZZIL&lt;a href=&quot;https://example.com/ZZIL&quot;&gt;CTRLS"),
        "live_onmouseover_attr": len(re.findall(r'<[^>]*\sonmouseover\s*=\s*"', text)),
        "onmouseover_any": text.count("onmouseover"),
        "quot": text.count("&quot;"),
    }


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def make_opener():
    jar = CookieJar()
    return urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar), NoRedirect()
    ), jar


def fetch(opener, url, data=None, follow=0, headers=None):
    cur_url, cur_data = url, data
    status, headers_d, body = 0, {}, ""
    for _ in range(follow + 1):
        hdrs = {"User-Agent": "il2-addfields-ci-probe"}
        if headers:
            hdrs.update(headers)
        req = urllib.request.Request(cur_url, data=cur_data, headers=hdrs)
        try:
            resp = opener.open(req, timeout=60)
            status, headers, body_b = resp.getcode(), resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            status, headers, body_b = e.code, e.headers, e.read()
        headers_d = {k.lower(): v for k, v in headers.items()}
        if status in (301, 302, 303, 307, 308) and "location" in headers_d and follow > 0:
            follow -= 1
            cur_url = urllib.parse.urljoin(cur_url, headers_d["location"])
            if status in (301, 302, 303):
                cur_data = None
            continue
        body = body_b.decode("utf-8", "replace")
        return status, headers_d, body
    return status, headers_d, body


def nonce_fields(html):
    out = {}
    for m in re.finditer(r"<input[^>]*>", html):
        tag = m.group(0)
        nm = re.search(r'name="([^"]+)"', tag)
        if not nm:
            continue
        if 'type="hidden"' not in tag and "type='hidden'" not in tag and "nonce" not in nm.group(1):
            continue
        vm = re.search(r'value="([^"]*)"', tag)
        out[nm.group(1)] = vm.group(1) if vm else ""
    return out


def find_key(obj, wanted):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == wanted:
                return v
            r = find_key(v, wanted)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, wanted)
            if r is not None:
                return r
    return None


def find_rate_ids(obj, out=None):
    if out is None:
        out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "rate_id" and isinstance(v, str) and v and v not in out:
                out.append(v)
            find_rate_ids(v, out)
    elif isinstance(obj, list):
        for v in obj:
            find_rate_ids(v, out)
    return out


def main():
    facts_path = os.path.join(OUT, "facts.json")
    try:
        with open(facts_path) as f:
            facts = json.load(f)
    except Exception as e:  # noqa: BLE001
        check("facts_json_loaded", False, f"{facts_path}: {e}")
        facts = {}
    R["meta"] = {
        "field_id": FIELD_ID,
        "wp_version": facts.get("wp_version"),
        "woo_version": facts.get("woo_version"),
        "product_id": facts.get("product_id"),
        "checkout_was_classic": facts.get("checkout_was_classic"),
        "checkout_swapped_to_classic": facts.get("checkout_swapped_to_classic"),
        "register_api_exists": facts.get("register_api_exists"),
        "orders_hpos": facts.get("orders_hpos"),
        "base": BASE,
        "admin_pass_present_env_only": bool(ADMIN_PASS),
        "cust_pass_present_env_only": bool(CUST_PASS),
    }
    line(f"IL2 Woo additional-fields CI probe marker=ZZIL field={FIELD_ID}")
    check("admin_pass_in_env", bool(ADMIN_PASS), "env-only, never recorded")
    check("cust_pass_in_env", bool(CUST_PASS), "env-only, never recorded")
    check("register_api_exists", facts.get("register_api_exists") == 1, facts.get("register_api_exists"))
    check("product_id_present", bool(facts.get("product_id")), facts.get("product_id"))

    checkout_url = facts.get("checkout_url") or (BASE + "/?page_id=%s" % facts.get("checkout_id"))
    pid = facts.get("product_id")
    gateway = facts.get("chosen_gateway") or "cod"

    # ---------- 1. Classic checkout guest POSTs (agent42) ----------
    classic_orders = {}
    for tag, mb, ms, exp_b, exp_s in [
        ("o1", O1_BILL, O1_SHIP, "ZZILB", "ZZILL"),
        ("o2", O2_MARK, O2_MARK, O2_MARK, O2_MARK),
    ]:
        opener, _jar = make_opener()
        st, hd, _body = fetch(opener, f"{BASE}/?add-to-cart={pid}", follow=3)
        R["steps"][f"classic_{tag}_addtocart_status"] = st
        st, hd, body = fetch(opener, checkout_url, follow=3)
        R["steps"][f"classic_{tag}_checkout_get_status"] = st
        check(f"classic_{tag}_form_has_legacy_billing_input",
              'name="billing_zztestfield"' in body, f"status={st}")
        check(f"classic_{tag}_form_has_legacy_shipping_input",
              'name="shipping_zztestfield"' in body)
        R["steps"][f"classic_{tag}_form_blocks_key_input_present"] = (
            f'name="{WCB_KEY}"' in body or f'name="{WCS_KEY}"' in body
        )
        ship_m = re.search(r'name="shipping_method\[0\]"[^>]*value="([^"]+)"', body) or \
            re.search(r'value="([^"]+)"[^>]*name="shipping_method\[0\]"', body)
        pay_m = re.search(r'name="payment_method"[^>]*value="([^"]+)"[^>]*checked', body) or \
            re.search(r'value="([^"]+)"[^>]*name="payment_method"', body)
        email = f"zzil{tag}@example.invalid"
        data = {
            "billing_first_name": "ZZIL", "billing_last_name": "Guest",
            "billing_company": "", "billing_address_1": "1 ZZIL Street", "billing_address_2": "",
            "billing_city": "ZZILtown", "billing_state": "CA", "billing_postcode": "94110",
            "billing_country": "US", "billing_phone": "+14155552671", "billing_email": email,
            "ship_to_different_address": "1",
            "shipping_first_name": "ZZIL", "shipping_last_name": "Guest",
            "shipping_company": "", "shipping_address_1": "2 ZZIL Street", "shipping_address_2": "",
            "shipping_city": "ZZILtown", "shipping_state": "CA", "shipping_postcode": "94110",
            "shipping_country": "US",
            "billing_zztestfield": mb, "shipping_zztestfield": ms,
            WCB_KEY: mb, WCS_KEY: ms,
            "payment_method": (pay_m.group(1) if pay_m else gateway),
            "order_comments": "",
            "woocommerce_checkout_place_order": "1",
        }
        if ship_m:
            data["shipping_method[0]"] = ship_m.group(1)
        data.update(nonce_fields(body))
        enc = urllib.parse.urlencode(data).encode()
        st, hd, post_body = fetch(opener, checkout_url, data=enc, follow=0)
        loc = hd.get("location", "")
        R["steps"][f"classic_{tag}_post_status"] = st
        check(f"classic_{tag}_post_redirects", st in (301, 302, 303), f"status={st}")
        m = re.search(r"order-received[/=](\d+)", loc)
        oid = int(m.group(1)) if m else 0
        if not oid:
            rc, out, err = wp("eval-file", os.path.join(SCRIPT_DIR, "find-order.php"), email)
            oid = int((out.strip().splitlines() or ["0"])[-1] or 0) if rc == 0 else 0
        classic_orders[tag] = oid
        R["steps"][f"classic_{tag}_order_id"] = oid
        check(f"classic_{tag}_order_created", oid > 0, f"order_id={oid}")
        if loc:
            _st2, _hd2, ty = fetch(opener, urllib.parse.urljoin(BASE, loc), follow=3)
            R["admin_counts"][f"classic_{tag}_thankyou"] = counts(ty)
        if oid:
            rc, stored, err = wp_json_file("dump-meta.php", str(oid))
            R["stored"][f"classic_{tag}"] = stored
            meta = (stored or {}).get("meta", {}) if isinstance(stored, dict) else {}
            check(f"classic_{tag}_wc_billing_absent", WCB_KEY not in meta, sorted(meta.keys()))
            check(f"classic_{tag}_wc_shipping_absent", WCS_KEY not in meta, sorted(meta.keys()))
            check(f"classic_{tag}_legacy_billing_clean",
                  meta.get("_billing_zztestfield") == exp_b, repr(meta.get("_billing_zztestfield")))
            check(f"classic_{tag}_legacy_shipping_clean",
                  meta.get("_shipping_zztestfield") == exp_s, repr(meta.get("_shipping_zztestfield")))

    # ---------- 2. Store API update-customer + checkout (agent50) ----------
    sopener, _sjar = make_opener()
    store = {"token_len": 0, "attempts": []}
    tok = {"token": None, "nonce": None}

    def sreq(method, route, bodyobj=None):
        url = BASE + "/?rest_route=/wc/store/v1/" + route
        hdrs = {"Content-Type": "application/json", "Accept": "application/json"}
        if tok["token"]:
            hdrs["Cart-Token"] = tok["token"]
        if tok["nonce"]:
            hdrs["Nonce"] = tok["nonce"]
        data = json.dumps(bodyobj).encode() if bodyobj is not None else None
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            resp = sopener.open(req, timeout=60)
            status, headers, raw = resp.getcode(), resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            status, headers, raw = e.code, e.headers, e.read()
        hd = {k.lower(): v for k, v in headers.items()}
        if hd.get("cart-token"):
            tok["token"] = hd["cart-token"]
            store["token_len"] = len(hd["cart-token"])
        if hd.get("nonce"):
            tok["nonce"] = hd["nonce"]
        text = raw.decode("utf-8", "replace")
        try:
            parsed = json.loads(text)
        except Exception:
            parsed = {"raw_tail": text[:300]}
        return status, parsed

    def addr(email=None, mark=""):
        a = {
            "first_name": "ZZIL", "last_name": "Guest", "company": "",
            "address_1": "3 ZZIL Street", "address_2": "", "city": "ZZILtown",
            "state": "CA", "postcode": "94110", "country": "US", FIELD_ID: mark,
        }
        if email:
            a["email"] = email
            a["phone"] = "+14155552671"
        return a

    bill_addr = addr("zzilstore@example.invalid", COMBINED_BILL)
    ship_addr = addr(None, COMBINED_SHIP)

    st, cart = sreq("GET", "cart")
    store["attempts"].append({"step": "cart_get", "status": st})
    check("storeapi_cart_get_200", st == 200, st)
    st, added = sreq("POST", "cart/add-item", {"id": pid, "quantity": 1})
    store["attempts"].append({"step": "add_item", "status": st})
    check("storeapi_add_item_2xx", str(st).startswith("2"), st)
    st, upd = sreq("POST", "cart/update-customer",
                   {"billing_address": bill_addr, "shipping_address": ship_addr})
    store["attempts"].append({"step": "update_customer", "status": st,
                              "error": (str(upd.get("message"))[:200] if isinstance(upd, dict) and upd.get("message") else None)})
    check("storeapi_update_customer_200", st == 200, st)
    echo_b = echo_s = None
    if isinstance(upd, dict):
        ba, sa = upd.get("billing_address") or {}, upd.get("shipping_address") or {}
        echo_b = ba.get(FIELD_ID) if isinstance(ba, dict) else None
        echo_s = sa.get(FIELD_ID) if isinstance(sa, dict) else None
    store["update_customer_echo_billing_field"] = echo_b
    store["update_customer_echo_shipping_field"] = echo_s
    check("storeapi_echo_billing_no_raw_b",
          isinstance(echo_b, str) and "ZZILB" in echo_b and "<b>" not in echo_b and "<b>ZZIL" not in echo_b,
          repr(echo_b))
    check("storeapi_echo_shipping_no_raw_link",
          isinstance(echo_s, str) and "ZZILL" in echo_s and '<a href="https://example.com/ZZIL"' not in echo_s,
          repr(echo_s))
    rate_ids = find_rate_ids(upd) if isinstance(upd, dict) else []
    rate_id = next((r for r in rate_ids if "flat_rate" in r), rate_ids[0] if rate_ids else None)
    store["chosen_rate_id"] = rate_id
    if rate_id:
        st, sel = sreq("POST", "cart/select-shipping-rate", {"rate_id": rate_id})
        store["attempts"].append({"step": "select_shipping_rate", "status": st})
    order_id = 0
    bodies = [{"billing_address": bill_addr, "shipping_address": ship_addr,
               "payment_method": gateway, "payment_data": []}]
    if rate_id:
        bodies.append({"billing_address": bill_addr, "shipping_address": ship_addr,
                       "payment_method": gateway, "payment_data": [],
                       "shipping_rates": [{"rate_id": rate_id, "package_id": 1}]})
    for i, cbody in enumerate(bodies):
        st, cresp = sreq("POST", "checkout", cbody)
        att = {"step": f"checkout_post_{i+1}", "status": st}
        if isinstance(cresp, dict):
            oid = cresp.get("order_id") or find_key(cresp, "order_id")
            att["order_id"] = oid
            att["message"] = (str(cresp.get("message"))[:250] if cresp.get("message") else None)
            pr = cresp.get("payment_result") if isinstance(cresp.get("payment_result"), dict) else {}
            att["payment_status"] = pr.get("payment_status") if pr else None
            if oid:
                order_id = int(oid)
        store["attempts"].append(att)
        if order_id:
            break
    store["order_id"] = order_id
    store["cart_token_len_only"] = store["token_len"]
    R["steps"]["storeapi"] = store
    check("storeapi_checkout_order_created", order_id > 0, store["attempts"])
    store_order_id = order_id
    if order_id:
        rc, stored, err = wp_json_file("dump-meta.php", str(order_id))
        R["stored"]["storeapi"] = stored
        meta = (stored or {}).get("meta", {}) if isinstance(stored, dict) else {}
        check("storeapi_stored_billing_clean",
              meta.get(WCB_KEY) == CLEAN_BILL, repr(meta.get(WCB_KEY)))
        check("storeapi_stored_shipping_clean",
              meta.get(WCS_KEY) == CLEAN_SHIP, repr(meta.get(WCS_KEY)))
        check("storeapi_stored_no_raw_tags",
              all("<" not in str(v) for v in meta.values()), sorted(meta.keys()))

    # ---------- 3. My-Account edit-address POST (agent50) ----------
    rc, out, err = wp("user", "get", "zzil52", "--field=ID")
    existing = (out.strip().splitlines() or [""])[-1].strip()
    if rc == 0 and existing.isdigit():
        rc2, _o, _e = wp("user", "update", "zzil52", f"--user_pass={CUST_PASS}")
        R["steps"]["myacct_customer_updated_rc"] = rc2
        cust_id = int(existing)
    else:
        rc2, _o, _e = wp("user", "create", "zzil52", "zzil52@example.invalid",
                         "--role=customer", f"--user_pass={CUST_PASS}")
        rc3, out3, _e3 = wp("user", "get", "zzil52", "--field=ID")
        cust_id = int((out3.strip().splitlines() or ["0"])[-1] or 0) if rc3 == 0 else 0
        R["steps"]["myacct_customer_create_rc"] = rc2
    R["steps"]["myacct_customer_id"] = cust_id
    check("myacct_customer_created", cust_id > 0, cust_id)

    c_opener, _cjar = make_opener()
    myacct_id = facts.get("myaccount_id")
    login_url = BASE + "/wp-login.php"
    fetch(c_opener, login_url, follow=0)
    ldata = urllib.parse.urlencode({
        "log": "zzil52", "pwd": CUST_PASS, "wp-submit": "Log In",
        "redirect_to": f"{BASE}/?page_id={myacct_id}", "testcookie": "1",
    }).encode()
    st, hd, _b = fetch(c_opener, login_url, data=ldata, follow=0)
    R["steps"]["myacct_login_status"] = st

    core = {"first_name": "ZZIL", "last_name": "Cust", "company": "",
            "address_1": "1 ZZIL Street", "address_2": "", "city": "ZZILtown",
            "state": "CA", "postcode": "94110", "country": "US"}
    for atype, mark, exp_clean in [
        ("billing", COMBINED_BILL, CLEAN_BILL),
        ("shipping", COMBINED_SHIP, CLEAN_SHIP),
    ]:
        edit_url = f"{BASE}/?page_id={myacct_id}&edit-address={atype}"
        st, hd, form_html = fetch(c_opener, edit_url, follow=3)
        R["steps"][f"myacct_{atype}_form_status"] = st
        zz_names = sorted(set(re.findall(r'name="([^"]*zztestfield[^"]*)"', form_html)))
        R["steps"][f"myacct_{atype}_form_zz_input_names"] = zz_names
        check(f"myacct_{atype}_form_has_blocks_key",
              f"_wc_{atype}/{FIELD_ID}" in zz_names, zz_names)
        check(f"myacct_{atype}_form_legacy_absent",
              f"{atype}_zztestfield" not in zz_names, zz_names)
        data = {f"{atype}_{k}": v for k, v in core.items()}
        if atype == "billing":
            data["billing_phone"] = "+14155552671"
            data["billing_email"] = "zzil52@example.invalid"
        data[f"_wc_{atype}/{FIELD_ID}"] = mark
        data[f"{atype}_zztestfield"] = mark
        data["action"] = "edit_address"
        data.update(nonce_fields(form_html))
        enc = urllib.parse.urlencode(data).encode()
        st, hd, _pb = fetch(c_opener, edit_url, data=enc, follow=0)
        R["steps"][f"myacct_{atype}_post_status"] = st
        check(f"myacct_{atype}_post_redirect", st in (301, 302, 303), st)
        st2, _hd2, after = fetch(c_opener, edit_url, follow=3)
        c = counts(after)
        R["admin_counts"][f"myacct_{atype}_edit_form_after"] = c
        check(f"myacct_{atype}_reform_no_live_onmouseover_attr",
              c.get("live_onmouseover_attr") == 0, c)
        check(f"myacct_{atype}_reform_no_raw_tags",
              c.get("raw_b_zzil") == 0 and c.get("raw_link_zzil") == 0, c)
        check(f"myacct_{atype}_reform_quote_escaped",
              (c.get("quot") or 0) > 0, c)

    if cust_id:
        rc, cust, err = wp_json_file("dump-customer.php", str(cust_id))
        if not isinstance(cust, dict):
            cust = {}
        R["stored"]["myacct_customer"] = cust
        um = (cust or {}).get("user_meta", {}) if isinstance(cust, dict) else {}
        # get_user_meta values may be lists; normalize scalars for compare
        def scalar(v):
            return v[0] if isinstance(v, list) and v else v
        check("myacct_stored_billing_clean",
              scalar(um.get(WCB_KEY)) == CLEAN_BILL or (cust or {}).get("billing_additional_via_customer") == CLEAN_BILL,
              repr({WCB_KEY: scalar(um.get(WCB_KEY))}))
        check("myacct_stored_shipping_clean",
              scalar(um.get(WCS_KEY)) == CLEAN_SHIP or (cust or {}).get("shipping_additional_via_customer") == CLEAN_SHIP,
              repr({WCS_KEY: scalar(um.get(WCS_KEY))}))
        check("myacct_legacy_billing_absent", "billing_zztestfield" not in um, sorted(um.keys()))
        check("myacct_legacy_shipping_absent", "shipping_zztestfield" not in um, sorted(um.keys()))

    # ---------- 4. Admin HTTP renders (counts only) ----------
    rc, out, err = wp("eval-file", os.path.join(SCRIPT_DIR, "create-control.php"))
    ctrl_id = int((out.strip().splitlines() or ["0"])[-1] or 0) if rc == 0 else 0
    R["steps"]["control_order_id"] = ctrl_id
    check("control_order_created", ctrl_id > 0, ctrl_id)

    a_opener, _ajar = make_opener()

    def admin_login():
        fetch(a_opener, login_url, follow=0)
        adata = urllib.parse.urlencode({
            "log": "admin", "pwd": ADMIN_PASS, "wp-submit": "Log In",
            "redirect_to": "/wp-admin/", "testcookie": "1",
        }).encode()
        st, _hd, _b = fetch(a_opener, login_url, data=adata, follow=0)
        # Warm the session: follow into /wp-admin/ so any admin-path auth
        # cookies are established before the first order fetch (round2's
        # first admin fetch landed on a login-like page; later ones worked).
        fetch(a_opener, BASE + "/wp-admin/", follow=3)
        return st

    st = admin_login()
    R["steps"]["admin_login_status"] = st
    check("admin_login_redirect", st in (301, 302, 303), st)

    hpos_yes = str(facts.get("orders_hpos", "")).lower() in ("yes", "1", "true")

    def admin_counts(label, oid):
        if not oid:
            return None
        url = (f"{BASE}/wp-admin/admin.php?page=wc-orders&action=edit&id={oid}" if hpos_yes
               else f"{BASE}/wp-admin/post.php?post={oid}&action=edit")
        c = None
        for attempt in (1, 2):
            st, hd, html = fetch(a_opener, url, follow=5)
            R["steps"][f"admin_{label}_status_attempt{attempt}"] = st
            R["steps"][f"admin_{label}_bytes_attempt{attempt}"] = len(html)
            R["steps"][f"admin_{label}_login_form_attempt{attempt}"] = 'name="log"' in html
            c = counts(html)
            if c.get("n_zzil"):
                break
            if attempt == 1:
                admin_login()  # re-establish session, then retry once
        R["steps"][f"admin_{label}_status"] = st
        R["admin_counts"][f"admin_{label}"] = c
        return c

    c = admin_counts("classic_o1", classic_orders.get("o1"))
    if c is not None:
        check("admin_classic_o1_markers_present", (c.get("n_zzil") or 0) > 0, c)
        check("admin_classic_o1_no_raw_b", c.get("raw_b_zzil") == 0, c)
        check("admin_classic_o1_no_raw_link", c.get("raw_link_zzil") == 0, c)
        check("admin_classic_o1_no_live_onmouseover", c.get("live_onmouseover_attr") == 0, c)

    c = admin_counts("storeapi", store_order_id)
    if c is not None:
        check("admin_storeapi_markers_present", (c.get("n_zzil") or 0) > 0, c)
        check("admin_storeapi_no_raw_b", c.get("raw_b_zzil") == 0, c)
        check("admin_storeapi_no_raw_link", c.get("raw_link_zzil") == 0, c)
        check("admin_storeapi_no_live_onmouseover", c.get("live_onmouseover_attr") == 0, c)

    c = admin_counts("control", ctrl_id)
    if c is not None:
        check("admin_control_billing_escaped", (c.get("esc_ctrlb") or 0) > 0, c)
        check("admin_control_billing_no_raw_b", c.get("raw_b_ctrlb") == 0, c)
        check("admin_control_shipping_raw_link_kses_post", (c.get("raw_ctrls_link") or 0) > 0, c)
        check("admin_control_shipping_edit_input_escaped", (c.get("esc_ctrls_link") or 0) > 0, c)

    # ---------- verdict / artifacts ----------
    passed = all(ch["pass"] for ch in R["checks"])
    nfail = sum(1 for ch in R["checks"] if not ch["pass"])
    R["verdict"] = {
        "pass": passed,
        "n_checks": len(R["checks"]),
        "n_fail": nfail,
        "summary": (
            "IL2 PASS: classic shortcode does not persist Blocks _wc_* keys (legacy wc_clean-stripped); "
            "Store API wp_kses([])-stripped stored meta; My-Account stored clean text, re-render escaped; "
            "admin renders of real orders show no raw markers, raw-meta control shows billing-escaped vs "
            "shipping-raw wp_kses_post asymmetry (HTML-only)."
            if passed else
            f"IL2 FAIL: {nfail} check(s) failed -- see checks[] in results.json (counts/stored meta only)."
        ),
    }
    line(R["verdict"]["summary"])
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "results.json"), "w") as f:
        json.dump(R, f, indent=1)
    with open(os.path.join(OUT, "summary.txt"), "w") as f:
        f.write("\n".join(LINES) + "\n")
    return 0 if passed else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        import traceback
        tb = traceback.format_exc()
        line(f"FAIL probe_exception {type(e).__name__}: {e}")
        print(tb[-1500:], flush=True)
        R["steps"]["probe_exception_traceback_tail"] = tb[-1500:]
        R["checks"].append({"name": "probe_exception", "pass": False, "detail": f"{e} | {tb[-600:]}"})
        try:
            os.makedirs(OUT, exist_ok=True)
            with open(os.path.join(OUT, "results.json"), "w") as f:
                json.dump(R, f, indent=1)
            with open(os.path.join(OUT, "summary.txt"), "w") as f:
                f.write("\n".join(LINES) + "\n")
        except Exception:
            pass
        sys.exit(1)
