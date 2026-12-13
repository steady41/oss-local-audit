# IL2-WOO-ADDFIELDS-CI — WooCommerce additional checkout fields in GitHub Actions

CI-only reproduction (agent42/agent50 local verdicts) on a throwaway
WP 7.2 + WooCommerce 11.3.2 + MySQL 8.0 install created inside the runner.
Dispatch `.github/workflows/woo-addfields.yml` (`woo-addfields-il2`).
No production access; no real data. GA3 files (`tests-woo/`, `woo-local.yml`)
are untouched — only the setup pattern is reused.

## Artificial precondition (loud)

Stock WooCommerce ships no `localtest/zztestfield` field. The fixture
`mu-plugin-addfields.php` is copied into the throwaway install's
`wp-content/mu-plugins/` by `run.sh` only, and discarded with the runner:

- Blocks API on `woocommerce_init`:
  `woocommerce_register_additional_checkout_field(['id'=>'localtest/zztestfield','label'=>'ZZILTestField','location'=>'address','type'=>'text','required'=>false])`
  (`address` = both billing and shipping groups).
- Legacy classic bridge via `woocommerce_checkout_fields`:
  `billing_zztestfield` / `shipping_zztestfield` text inputs.

## What probe.py asserts (ZZIL markers)

1. **Classic checkout** (`[woocommerce_checkout]` shortcode, guest POST):
   Blocks `_wc_*` keys → **absent** from order meta; legacy bridge keys →
   stored `wc_clean`-stripped (`ZZIL<b>B</b>` → `ZZILB`; quote-breakout
   `ZZIL" onmouseover="x` verbatim as text).
2. **Store API**: `cart/update-customer` echo tag-stripped, and checkout
   order meta exactly `ZZILB" onmouseover="x` / `ZZILL" onmouseover="x`
   (`wp_kses([])`).
3. **My-Account** edit-address POST: Blocks keys stored clean text,
   legacy keys ignored, edit-form re-render `&quot;`-escaped with no live
   `onmouseover` attribute.
4. **Admin order render** (HTTP, counts only): real classic/Store orders
   show no raw ZZIL tags/links; raw-`_wc_*`-meta control order shows
   billing escaped (`&lt;b&gt;`) vs shipping raw `wp_kses_post` link —
   the HTML-only asymmetry.

## Artifacts (redacted)

`results.json` (checks, stored ZZIL meta, admin counts; cart-token length
only), `summary.txt`, `facts.json`. CI-generated admin/customer passwords
are env-only (`IL2_ADMIN_PASS`/`IL2_CUST_PASS`, generated in `run.sh`) and
never printed or uploaded. No HTML pages are saved.
