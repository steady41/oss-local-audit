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
$order = wc_get_order( $order_id );
if ( ! $order ) {
	fwrite( STDERR, "order not found\n" );
	exit( 3 );
}
$GLOBALS['theorder'] = $order;
ob_start();
WC_Meta_Box_Order_Data::output( $order );
$html = ob_get_clean();
file_put_contents( $out, $html );
echo 'RENDER_BYTES=' . strlen( $html ) . "\n";
