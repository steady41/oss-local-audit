<?php
// Agent257: one real playground_cors_proxy_maybe_rate_limit() call per process.
// Valid-IP path may exit (429) inside the function, so it cannot loop in-process.
// Usage: php subprocess-real.php <cors-proxy-config.php> <case>
// Cases: malformed | xff-list | spaces | valid | missing-xff | missing-both
error_reporting(E_ALL);
ini_set('display_errors', '1');

$config = $argv[1] ?? '';
$case = $argv[2] ?? '';

// The source checks boolean returns from mysqli calls (written for
// MYSQLI_REPORT_OFF behaviour). PHP >= 8.1 defaults to exceptions, which
// would throw inside the constructor before obtain_token() runs; restore
// the assumed mode so the source's own branch logic is exercised.
if (function_exists('mysqli_report')) {
    mysqli_report(MYSQLI_REPORT_OFF);
}
// Dummy DB constants: loopback only. No server expected on 127.0.0.1:3306;
// connect/auth failure makes obtain_token() return false (!connected).
if (!defined('DB_HOST')) define('DB_HOST', '127.0.0.1');
if (!defined('DB_USER')) define('DB_USER', 'agent257');
if (!defined('DB_PASSWORD')) define('DB_PASSWORD', 'agent257');
if (!defined('DB_NAME')) define('DB_NAME', 'agent257');

require $config;

unset($_SERVER['HTTP_X_IP_PROXY_TYPE']);
$_SERVER['REMOTE_ADDR'] = '203.0.113.10';
unset($_SERVER['HTTP_X_FORWARDED_FOR']);

switch ($case) {
    case 'malformed':
        $_SERVER['HTTP_X_FORWARDED_FOR'] = 'not-an-ip';
        break;
    case 'xff-list':
        $_SERVER['HTTP_X_FORWARDED_FOR'] = '1.2.3.4, 203.0.113.10';
        break;
    case 'spaces':
        $_SERVER['HTTP_X_FORWARDED_FOR'] = '   ';
        break;
    case 'valid':
        $_SERVER['HTTP_X_FORWARDED_FOR'] = '203.0.113.10';
        break;
    case 'missing-xff':
        break; // REMOTE_ADDR fallback only
    case 'missing-both':
        unset($_SERVER['REMOTE_ADDR']);
        break;
    default:
        echo "SUBPROCESS_BAD_CASE=true\n";
        exit(2);
}

try {
    $r = playground_cors_proxy_maybe_rate_limit();
    echo 'SUBPROCESS_RETURN=' . var_export($r, true) . "\n";
    echo "SUBPROCESS_RETURNED_NORMALLY=true\n";
    // Caller cors-proxy.php:55-56 ignores the return value and proceeds.
    echo "SUBPROCESS_CONTINUED=true\n";
} catch (Throwable $e) {
    echo 'SUBPROCESS_EXCEPTION=' . get_class($e) . "\n";
    echo "SUBPROCESS_CONTINUED=false\n";
}
