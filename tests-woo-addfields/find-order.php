<?php
/**
 * CI-ONLY (wp eval-file, arg = billing email). Fallback order lookup by
 * email if the classic-checkout redirect did not carry the order id.
 */
$o = wc_get_orders(
	array(
		'billing_email' => $args[0],
		'limit'         => 1,
		'orderby'       => 'ID',
		'order'         => 'DESC',
	)
);
echo $o ? (string) $o[0]->get_id() : '0';
