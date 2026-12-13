# GA3 WooCommerce dynamic checks (CI-only)

Dynamic follow-up to automattic agent18 (`agent18-woo-shipping-trace.md`):
core shipping fields are dead for stored-XSS on default installs
(input `sanitize_text_field`; formatted address `esc_html`; core fields
`show => false` in the admin detail loop). The only residual is a field a
plugin un-hides via `woocommerce_admin_shipping_fields`, rendered at
`class-wc-meta-box-order-data.php:717` through `wp_kses_post`.

`.github/workflows/woo-local.yml` runs `tests-woo/run.sh` on a throwaway
WP + MySQL + WooCommerce release install in the runner:

1. Creates a product + order via wp-cli programmatic setters with `ZZGA3…`
   markers (`<b>`, `<a>`, `<img onerror>`, `<script>`) — agent18's positive
   control bypassing checkout sanitizers deliberately.
2. Renders the admin order meta box via `WC_Meta_Box_Order_Data::output()`
   captured in wp-cli (robust to HPOS/legacy admin URLs and cookie login).
3. Copies the CI-only mu-plugin fixture (`mu-plugin-unhide-shipping.php`)
   that un-hides shipping fields, renders again, and classifies
   escaped (`&lt;b&gt;`) vs raw (`<b>`) marker contexts (capped snippets).
4. Store API sanity: guest cart via REST on loopback `php -S`, adds items
   with bogus client-supplied price/total fields, asserts the server total
   stays server-computed. Only HTTP status + `totals.total` are recorded.

No production access; all data is local CI instance data with dummy values.
