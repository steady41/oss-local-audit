<?php
/**
 * CI-ONLY TEST FIXTURE — ARTIFICIAL PRECONDITION. DO NOT INSTALL IN PRODUCTION.
 * DO NOT SHIP.
 *
 * IL2-WOO-ADDFIELDS-CI fixture (reproduction of the agent42/agent50 local
 * test setup, in CI only). Stock WooCommerce ships NO such field; this
 * mu-plugin exists solely so the CI probe has a Blocks-registered
 * additional checkout field to submit markers against:
 *
 *   - Blocks registration API (`woocommerce_init`):
 *     woocommerce_register_additional_checkout_field([
 *       'id' => 'localtest/zztestfield', 'label' => 'ZZILTestField',
 *       'location' => 'address', 'type' => 'text', 'required' => false ])
 *     ('address' covers BOTH billing and shipping groups; stored order
 *     meta keys are _wc_billing/localtest/zztestfield and
 *     _wc_shipping/localtest/zztestfield. The documented API requires
 *     namespace/name ids.)
 *
 *   - Legacy classic-checkout bridge (same file, agent42 style): the
 *     `woocommerce_checkout_fields` filter adds text inputs
 *     billing_zztestfield / shipping_zztestfield — the only mechanism the
 *     classic [woocommerce_checkout] shortcode form/post handler knows.
 *     These store as _billing_zztestfield / _shipping_zztestfield meta.
 *
 * The two key styles are reported separately by tests-woo-addfields/probe.py
 * throughout, exactly as agent42/agent50 did locally. run.sh copies this
 * file into wp-content/mu-plugins/ inside the throwaway CI WordPress
 * install only; the runner (and the install) is then discarded.
 */
add_action(
	'woocommerce_init',
	static function () {
		if ( ! function_exists( 'woocommerce_register_additional_checkout_field' ) ) {
			return;
		}
		woocommerce_register_additional_checkout_field(
			array(
				'id'       => 'localtest/zztestfield',
				'label'    => 'ZZILTestField',
				'location' => 'address',
				'type'     => 'text',
				'required' => false,
			)
		);
	}
);
add_filter(
	'woocommerce_checkout_fields',
	static function ( $fields ) {
		$fields['billing']['billing_zztestfield']   = array(
			'label'    => 'ZZILTestField',
			'required' => false,
			'type'     => 'text',
		);
		$fields['shipping']['shipping_zztestfield'] = array(
			'label'    => 'ZZILTestField',
			'required' => false,
			'type'     => 'text',
		);
		return $fields;
	}
);
