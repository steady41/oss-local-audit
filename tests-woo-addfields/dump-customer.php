<?php
/**
 * CI-ONLY (wp eval-file, arg = user id). Echoes JSON of user meta keys
 * filtered to zz|_wc_ plus the two Blocks additional-field values via
 * WC_Customer (My-Account POST surface, agent50). No credentials.
 */
$uid  = (int) $args[0];
$rows = array();
foreach ( get_user_meta( $uid ) as $k => $v ) {
	if ( strpos( $k, 'zz' ) !== false || strpos( $k, '_wc_' ) !== false ) {
		$rows[ $k ] = $v;
	}
}
$c = new WC_Customer( $uid );
echo json_encode(
	array(
		'id'                             => $uid,
		'user_meta'                      => $rows,
		'billing_additional_via_customer'  => $c->get_meta( '_wc_billing/localtest/zztestfield' ),
		'shipping_additional_via_customer' => $c->get_meta( '_wc_shipping/localtest/zztestfield' ),
	)
);
