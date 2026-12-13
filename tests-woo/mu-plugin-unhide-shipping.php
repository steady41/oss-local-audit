<?php
/**
 * CI-ONLY TEST FIXTURE — DO NOT INSTALL IN PRODUCTION. DO NOT SHIP.
 *
 * GA3 fixture: un-hides core shipping fields in the admin order meta box by
 * flipping `show => false` to `true` via the `woocommerce_admin_shipping_fields`
 * filter. This simulates a (trusted) third-party plugin that exposes those
 * fields in the detail loop at class-wc-meta-box-order-data.php:717, which
 * renders via wp_kses_post() without the billing loop's esc_html branch.
 * tests-woo/run.sh copies this file into wp-content/mu-plugins/ inside the
 * throwaway CI WordPress install only, renders the meta box, then the runner
 * is discarded. It is never loaded anywhere else.
 */
add_filter(
	'woocommerce_admin_shipping_fields',
	static function ( $fields ) {
		foreach ( array( 'company', 'first_name', 'last_name', 'address_1', 'address_2', 'city', 'postcode', 'state', 'country' ) as $key ) {
			if ( isset( $fields[ $key ] ) ) {
				$fields[ $key ]['show'] = true;
			}
		}
		return $fields;
	}
);
