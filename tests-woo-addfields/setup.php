<?php
/**
 * CI-ONLY (run via `wp eval-file` inside the throwaway IL2 CI install).
 * Idempotent fixture setup (agent42/agent50 local setup, adapted):
 * product, flat-rate shipping, COD, guest checkout on, coming-soon off,
 * checkout page swapped to the classic [woocommerce_checkout] shortcode.
 * Echoes one JSON line of facts consumed by run.sh/probe.py.
 * Output contains no credentials.
 */
$out = array();

$out['wp_version']  = get_bloginfo( 'version' );
$out['woo_version'] = defined( 'WC_VERSION' ) ? WC_VERSION : '';

$cid = (int) get_option( 'woocommerce_checkout_page_id' );
$out['checkout_id'] = $cid;
$content = (string) get_post_field( 'post_content', $cid );
$out['checkout_was_classic'] = ( strpos( $content, '[woocommerce_checkout]' ) !== false ) ? 1 : 0;
if ( ! $out['checkout_was_classic'] ) {
	wp_update_post(
		array(
			'ID'           => $cid,
			'post_content' => '[woocommerce_checkout]',
		)
	);
}
$out['checkout_swapped_to_classic'] = $out['checkout_was_classic'] ? 0 : 1;
$out['checkout_url'] = get_permalink( $cid );

$out['myaccount_id']  = (int) get_option( 'woocommerce_myaccount_page_id' );
$out['myaccount_url'] = get_permalink( $out['myaccount_id'] );

update_option( 'woocommerce_enable_guest_checkout', 'yes' );
$out['guest_checkout'] = get_option( 'woocommerce_enable_guest_checkout' );
update_option( 'woocommerce_coming_soon', 'no' );

// Product: reuse first purchasable non-virtual priced product, else create.
$pid = 0;
foreach ( get_posts( array( 'post_type' => 'product', 'post_status' => 'publish', 'numberposts' => 80, 'fields' => 'ids' ) ) as $id ) {
	$p = wc_get_product( $id );
	if ( $p && $p->is_purchasable() && (float) $p->get_price() > 0 && ! $p->is_virtual() ) {
		$pid = $id;
		break;
	}
}
$created = false;
if ( ! $pid ) {
	$p = new WC_Product_Simple();
	$p->set_name( 'ZZIL Test Product' );
	$p->set_regular_price( '10' );
	$p->set_status( 'publish' );
	$p->set_stock_status( 'instock' );
	$p->set_manage_stock( false );
	$p->set_virtual( false );
	$pid = $p->save();
	$created = true;
}
$out['product_id']      = $pid;
$out['product_created'] = $created;

// Flat-rate shipping in zone 0 (agent42 left a $5 flat rate; CI creates it).
$has_flat = false;
foreach ( WC_Shipping_Zones::get_zones() as $zone ) {
	$z = new WC_Shipping_Zone( $zone->id );
	foreach ( $z->get_shipping_methods() as $meth ) {
		if ( 'flat_rate' === $meth->id ) {
			$has_flat = true;
		}
	}
}
$z0 = new WC_Shipping_Zone( 0 );
foreach ( $z0->get_shipping_methods() as $meth ) {
	if ( 'flat_rate' === $meth->id ) {
		$has_flat = true;
	}
}
$ship_created = false;
if ( ! $has_flat ) {
	$z0->add_shipping_method( 'flat_rate' );
	foreach ( $z0->get_shipping_methods() as $meth ) {
		if ( 'flat_rate' === $meth->id ) {
			$meth->update_option( 'cost', '5' );
		}
	}
	$ship_created = true;
}
$out['shipping_flat_created'] = $ship_created;

// COD enabled (merged, other settings preserved).
$cod = get_option( 'woocommerce_cod_settings' );
if ( ! is_array( $cod ) ) {
	$cod = array();
}
$cod['enabled'] = 'yes';
update_option( 'woocommerce_cod_settings', $cod );

$gws = array();
foreach ( WC()->payment_gateways()->payment_gateways() as $id => $g ) {
	$gws[ $id ] = $g->enabled;
}
$out['gateways']        = $gws;
$out['chosen_gateway']  = ! empty( $gws['cod'] ) && 'yes' === $gws['cod'] ? 'cod' : 'cod';
$out['orders_hpos']     = (string) get_option( 'woocommerce_custom_orders_table_enabled' );
$out['register_api_exists'] = function_exists( 'woocommerce_register_additional_checkout_field' ) ? 1 : 0;

echo json_encode( $out );
