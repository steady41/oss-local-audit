<?php
/**
 * CI-ONLY (wp eval-file, arg = order id). Echoes JSON of order meta keys
 * filtered to zz|_wc_ (the IL2 additional-field surfaces). Values are the
 * ZZIL test markers only — no credentials or PII beyond fixture data.
 */
$o = wc_get_order( (int) $args[0] );
if ( ! $o ) {
	echo json_encode( array( 'id' => (int) $args[0], 'status' => 'notfound', 'meta' => array() ) );
	return;
}
$rows = array();
foreach ( $o->get_meta_data() as $m ) {
	$k = $m->key;
	if ( strpos( $k, 'zz' ) !== false || strpos( $k, '_wc_' ) !== false ) {
		$rows[ $k ] = $m->value;
	}
}
echo json_encode(
	array(
		'id'     => $o->get_id(),
		'status' => $o->get_status(),
		'meta'   => $rows,
	)
);
