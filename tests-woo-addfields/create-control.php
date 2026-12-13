<?php
/**
 * CI-ONLY positive control (agent42 §4): creates an order with RAW
 * _wc_billing/localtest/zztestfield / _wc_shipping/localtest/zztestfield
 * meta written directly via update_meta_data() — i.e. a trusted-code
 * writer that bypasses every input sanitizer on purpose. Used only to
 * prove the admin render sinks (billing esc_html vs shipping
 * wp_kses_post asymmetry). This is NOT a checkout submission.
 */
$o = wc_create_order();
$o->set_status( 'pending' );
$o->set_billing_email( 'zzilctrl@example.invalid' );
$o->set_billing_first_name( 'ZZIL' );
$o->set_billing_last_name( 'Ctrl' );
$o->set_shipping_first_name( 'ZZIL' );
$o->set_shipping_last_name( 'Ctrl' );
$o->update_meta_data( '_wc_billing/localtest/zztestfield', 'ZZIL<b>CTRLB</b>' );
$o->update_meta_data( '_wc_shipping/localtest/zztestfield', 'ZZIL<a href="https://example.com/ZZIL">CTRLS</a>' );
$id = $o->save();
echo (string) $id;
