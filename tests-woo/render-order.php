<?php
/**
 * CI-ONLY (run via `wp eval-file` inside the throwaway GA3 CI install).
 * Renders the admin order meta box directly (robust vs scraping wp-admin:
 * no cookie login, no HPOS-vs-legacy admin URL differences) by calling
 * WC_Meta_Box_Order_Data::output() with the WC_Order object and capturing
 * buffered HTML to $GA3_RENDER_OUT. Env: GA3_ORDER_ID, GA3_RENDER_OUT.
 */
ini_set( 'display_errors', '0' );
$order_id = absint( getenv( 'GA3_ORDER_ID' ) );
$out      = getenv( 'GA3_RENDER_OUT' );
if ( ! $order_id || ! $out ) {
	fwrite( STDERR, "GA3_ORDER_ID/GA3_RENDER_OUT missing\n" );
	exit( 2 );
}
wp_set_current_user( 1 ); // CI admin created by run.sh.
// wp-cli is not an admin request, so Woo's admin includes are not loaded.
// Load the admin text-input helpers + meta-box class explicitly.
$woo_admin = WP_PLUGIN_DIR . '/woocommerce/includes/admin/';
require_once $woo_admin . 'wc-admin-functions.php';
require_once $woo_admin . 'wc-meta-box-functions.php'; // woocommerce_wp_text_input/select/...
require_once $woo_admin . 'meta-boxes/class-wc-meta-box-order-data.php';
$order = wc_get_order( $order_id );
if ( ! $order ) {
	fwrite( STDERR, "order not found\n" );
	exit( 3 );
}
$GLOBALS['theorder'] = $order;
try {
	ob_start();
	WC_Meta_Box_Order_Data::output( $order );
	$html = ob_get_clean();
} catch ( Throwable $e ) {
	if ( ob_get_level() > 0 ) {
		file_put_contents( $out, ob_get_clean() ); // preserve partial buffer for debugging
	}
	fwrite( STDERR, 'RENDER_ERROR ' . $e->getMessage() . ' @ ' . $e->getFile() . ':' . $e->getLine() . "\n" );
	exit( 4 );
}
file_put_contents( $out, $html );
echo 'RENDER_BYTES=' . strlen( $html ) . "\n";
