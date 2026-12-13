<?php
/**
 * CI-ONLY (run via `wp eval-file` inside the throwaway GA3 CI install).
 * Creates a published $10 product and a guest order whose shipping/billing
 * fields contain ZZGA3 markers, using programmatic setters. This is agent18's
 * positive control: setters store raw (set_address_prop does no sanitization),
 * bypassing checkout sanitizers on purpose, to test the render-side sinks.
 * Local CI instance data only; no real PII.
 */
$product = new WC_Product_Simple();
$product->set_name( 'GA3 Test Product' );
$product->set_regular_price( '10.00' );
$product->set_status( 'publish' );
$product->set_sku( 'GA3-001' );
$product_id = $product->save();

$order = wc_create_order( array( 'customer_id' => 0 ) );
$order->set_payment_method( 'cod' );
$order->set_payment_method_title( 'Cash on delivery' );
$order->set_currency( 'USD' );

// Shipping: markers for <b>, <a>, <img onerror>, <script>.
$order->set_shipping_first_name( 'ZZGA3<b>FIRST</b>' );
$order->set_shipping_last_name( 'ZZGA3LAST' );
$order->set_shipping_company( 'ZZGA3<b>MARK</b> <a href="https://example.com/ga3">ZZGA3LINK</a><img src="https://127.0.0.1:9/xZZGA3" onerror="window.ZZGA3=1"><script>window.ZZGA3S=1</script>' );
$order->set_shipping_address_1( 'ZZGA3<b>ADDR1</b>' );
$order->set_shipping_address_2( 'ZZGA3ADDR2' );
$order->set_shipping_city( 'ZZGA3City' );
$order->set_shipping_postcode( '12345' );
$order->set_shipping_country( 'US' );
$order->set_shipping_state( 'CA' );
$order->set_shipping_phone( '+1ZZGA3<b>PHONE</b>' );

// Billing: contrast marker (billing detail loop has esc_html branch).
$order->set_billing_first_name( 'ZZGA3<b>BFIRST</b>' );
$order->set_billing_last_name( 'ZZGA3BLAST' );
$order->set_billing_company( 'ZZGA3<b>BILLMARK</b>' );
$order->set_billing_address_1( 'ZZGA3BADDR' );
$order->set_billing_city( 'ZZGA3BCity' );
$order->set_billing_postcode( '12345' );
$order->set_billing_country( 'US' );
$order->set_billing_state( 'CA' );
$order->set_billing_email( 'ga3@example.com' );
$order->set_billing_phone( '+1ZZGA3<b>BPHONE</b>' );

$order->add_product( wc_get_product( $product_id ), 1 );
$order->calculate_totals();
$order->save();

$reloaded = wc_get_order( $order->get_id() );
echo 'PRODUCT_ID=' . $product_id . "\n";
echo 'ORDER_ID=' . $order->get_id() . "\n";
echo 'STORED_SHIPPING_COMPANY=' . $reloaded->get_shipping_company() . "\n";
echo 'STORED_SHIPPING_PHONE=' . $reloaded->get_shipping_phone() . "\n";
