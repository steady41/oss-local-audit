<?php
// Agent257 PLAYGROUND-P2-VERIFY harness (Agent236 P2).
//
// P2: deployment rate limiter fails open on invalid/spoofed XFF.
//   php-cors-proxy-deployment/cors-proxy-config.php:181-187 (identical copy in
//   website-deployment/): $remote_ip = HTTP_X_FORWARDED_FOR ?? REMOTE_ADDR;
//   if FILTER_VALIDATE_IP fails -> error_log + return false (no exit, no DB).
//   Caller cors-proxy.php:55-56 calls it bare; return value ignored.
//
// Boundary: the function IS directly callable for the invalid/fallback
// branches (they return before any DB use) -- exercised for real, one call
// per subprocess (subprocess-real.php), including valid-IP subprocesses where
// the MySQL-backed token bucket is unreachable on loopback.
// Counting/threshold semantics live in SQL in obtain_token() (:67-168) and
// need MySQL, so Part B is a LABELLED REPLICATION of the exact branch logic
// at :181-198 using the real playground_ip_to_a_64_subnet() and real config
// classes from the checkout, with a tmp-file fixture counter store:
//   initial tokens = capacity; consume 1 if >0 else deny (=429+exit in real).
// Test capacity is 3 (real default 1000 asserted separately) to keep the
// threshold loop short; token arithmetic is otherwise identical.
//
// Usage: php harness-p2.php <deployment-config> <website-config> <cors-proxy.php> <subprocess-real.php>
// Booleans only. No external fetch; subprocess DB attempt is 127.0.0.1 only.

error_reporting(E_ALL & ~E_WARNING);
ini_set('display_errors', '0');

function out($key, $value) {
    echo 'AGENT257_RESULT ' . $key . '=' . ($value ? 'true' : 'false') . "\n";
}

$cfgPath = $argv[1] ?? '';
$cfg2Path = $argv[2] ?? '';
$callerPath = $argv[3] ?? '';
$subprocess = $argv[4] ?? '';

if (!is_file($cfgPath) || !is_file($cfg2Path) || !is_file($callerPath) || !is_file($subprocess)) {
    out('SETUP_FILES_PRESENT', false);
    exit(2);
}
out('SETUP_FILES_PRESENT', true);
require $cfgPath; // real functions/classes; second copy only hash-compared

// ---------- Static trace (from checkout sources) ----------
$src = file_get_contents($cfgPath);
$callerSrc = file_get_contents($callerPath);

$fnStart = strpos($src, 'function playground_cors_proxy_maybe_rate_limit');
$fnEnd = strpos($src, 'function playground_ip_to_a_64_subnet', $fnStart);
$fnBody = ($fnStart !== false && $fnEnd !== false)
    ? substr($src, $fnStart, $fnEnd - $fnStart) : '';
$ifPos = strpos($fnBody, 'if (filter_var($remote_ip, FILTER_VALIDATE_IP) === false)');
$bucketPos = strpos($fnBody, '$token_bucket = new PlaygroundCorsProxyTokenBucket()');
$invalidBlock = ($ifPos !== false && $bucketPos !== false && $bucketPos > $ifPos)
    ? substr($fnBody, $ifPos, $bucketPos - $ifPos) : '';

out('STATIC_FN_EXTRACTED', $fnBody !== '' && $invalidBlock !== '');
out('STATIC_XFF_FALLBACK_EXPR', strpos($fnBody, "\$_SERVER['HTTP_X_FORWARDED_FOR'] ?? \$_SERVER['REMOTE_ADDR']") !== false);
out('STATIC_INVALID_BRANCH_RETURNS_FALSE', strpos($invalidBlock, 'return false') !== false);
out('STATIC_INVALID_BRANCH_NO_EXIT', $invalidBlock !== '' && strpos($invalidBlock, 'exit') === false);
out('STATIC_INVALID_BRANCH_NO_429', $invalidBlock !== '' && strpos($invalidBlock, '429') === false);
out('STATIC_VALID_PATH_429_EXIT', strpos($fnBody, 'http_response_code(429)') !== false && strpos($fnBody, 'exit') !== false);
out('STATIC_TRUST_WP_CLOUD_COMMENT', strpos($fnBody, 'trusting WP Cloud') !== false);
out('STATIC_CALLER_BARE_CALL', strpos($callerSrc, 'playground_cors_proxy_maybe_rate_limit();') !== false);
out('STATIC_CALLER_IGNORES_RETURN', strpos($callerSrc, '= playground_cors_proxy_maybe_rate_limit') === false
    && strpos($callerSrc, 'if (playground_cors_proxy_maybe_rate_limit') === false);
out('STATIC_COPIES_IDENTICAL', hash_file('sha256', $cfgPath) === hash_file('sha256', $cfg2Path));

$realCfg = playground_cors_proxy_get_token_bucket_config('UNK');
out('REAL_DEFAULT_CAPACITY_1000', $realCfg->capacity === 1000);
out('REAL_DEFAULT_FILL_100', $realCfg->fill_rate_per_minute === 100);

// ---------- Part A: REAL function, one call per subprocess ----------
function run_real($subprocess, $config, $case) {
    $cmd = escapeshellarg(PHP_BINARY) . ' ' . escapeshellarg($subprocess)
        . ' ' . escapeshellarg($config) . ' ' . escapeshellarg($case) . ' 2>&1';
    $lines = [];
    $code = 0;
    exec($cmd, $lines, $code);
    return [implode("\n", $lines), $code];
}

[$t, $c] = run_real($subprocess, $cfgPath, 'malformed');
$realMalformedReturnFalse = strpos($t, 'SUBPROCESS_RETURN=false') !== false;
$realMalformedContinued = strpos($t, 'SUBPROCESS_CONTINUED=true') !== false;
$realMalformedNo429 = strpos($t, 'Rate limit exceeded') === false;
out('REAL_MALFORMED_RETURNS_FALSE', $realMalformedReturnFalse);
out('REAL_MALFORMED_CONTINUED', $realMalformedContinued);
out('REAL_MALFORMED_NO_429', $realMalformedNo429);
out('REAL_MALFORMED_FAIL_OPEN', $realMalformedReturnFalse && $realMalformedContinued && $realMalformedNo429);

[$t, $c] = run_real($subprocess, $cfgPath, 'xff-list');
out('REAL_XFF_LIST_RETURNS_FALSE_CONTINUED', strpos($t, 'SUBPROCESS_RETURN=false') !== false
    && strpos($t, 'SUBPROCESS_CONTINUED=true') !== false);

[$t, $c] = run_real($subprocess, $cfgPath, 'spaces');
out('REAL_SPACES_RETURNS_FALSE_CONTINUED', strpos($t, 'SUBPROCESS_RETURN=false') !== false
    && strpos($t, 'SUBPROCESS_CONTINUED=true') !== false);

// Valid single XFF, DB unreachable on loopback (REPORT_OFF in subprocess):
// obtain_token() returns false (!connected) -> http 429 + echo + exit.
[$t, $c] = run_real($subprocess, $cfgPath, 'valid');
$realValid429 = strpos($t, 'Rate limit exceeded') !== false;
$realValidNotContinued = strpos($t, 'SUBPROCESS_CONTINUED=true') === false;
out('REAL_VALID_REACHES_TOKEN_CHECK_429', $realValid429);
out('REAL_VALID_EXITS_NOT_CONTINUED', $realValidNotContinued);
out('REAL_VALID_DB_DOWN_FAIL_CLOSED_429', $realValid429 && $realValidNotContinued);

// Missing XFF: fallback to REMOTE_ADDR (valid) -> same token-check path.
[$t, $c] = run_real($subprocess, $cfgPath, 'missing-xff');
out('REAL_MISSING_XFF_FALLBACK_REACHES_TOKEN_429', strpos($t, 'Rate limit exceeded') !== false
    && strpos($t, 'SUBPROCESS_CONTINUED=true') === false);

// Missing both: remote_ip is null -> FILTER_VALIDATE_IP fails -> return false.
[$t, $c] = run_real($subprocess, $cfgPath, 'missing-both');
out('REAL_MISSING_BOTH_RETURNS_FALSE_CONTINUED', strpos($t, 'SUBPROCESS_RETURN=false') !== false
    && strpos($t, 'SUBPROCESS_CONTINUED=true') !== false);

// ---------- Part B: LABELLED REPLICATION of :181-198 branch + SQL semantics ----------
function store_load($file) {
    if (!is_file($file)) return [];
    $d = json_decode((string) file_get_contents($file), true);
    return is_array($d) ? $d : [];
}
function store_save($file, $store) {
    file_put_contents($file, json_encode($store));
}
// Mirrors obtain_token() SQL: bucket starts at capacity, consume 1 per
// request, deny (real: 429+exit) when exhausted. Key = real subnet function.
function repl_obtain($ip, $capacity, $file, &$keyUsed) {
    $keyUsed = playground_ip_to_a_64_subnet($ip);
    $store = store_load($file);
    if (!array_key_exists($keyUsed, $store)) $store[$keyUsed] = $capacity;
    if ($store[$keyUsed] <= 0) { store_save($file, $store); return false; }
    $store[$keyUsed]--;
    store_save($file, $store);
    return true;
}
// Exact branch replication of maybe_rate_limit() minus DB/exit: invalid key
// -> return false and caller proceeds ($proceeds=true, fail-open); valid key
// -> token check, deny means real code exits 429 ($proceeds=false).
function repl_request($capacity, $file, &$proceeds, &$keyUsed, &$returned) {
    $remote_ip = $_SERVER['HTTP_X_FORWARDED_FOR'] ?? $_SERVER['REMOTE_ADDR'];
    if (filter_var($remote_ip, FILTER_VALIDATE_IP) === false) {
        $returned = false; $proceeds = true; $keyUsed = null;
        return false;
    }
    $ok = repl_obtain($remote_ip, $capacity, $file, $keyUsed);
    $returned = $ok; $proceeds = $ok;
    return $ok;
}
function set_server($xff, $remote) {
    unset($_SERVER['HTTP_X_FORWARDED_FOR'], $_SERVER['HTTP_X_IP_PROXY_TYPE']);
    if ($xff !== null) $_SERVER['HTTP_X_FORWARDED_FOR'] = $xff;
    $_SERVER['REMOTE_ADDR'] = $remote;
}
function fresh_store() {
    $f = tempnam(sys_get_temp_dir(), 'agent257-rl-');
    file_put_contents($f, '{}');
    return $f;
}

$CAP = 3; // test capacity (real default 1000 asserted above); logic identical

// Case 1: valid single XFF -> counted, limited after threshold.
$store1 = fresh_store();
set_server('203.0.113.10', '198.51.100.1'); // XFF must win over REMOTE_ADDR
$seq = []; $keyUsed = null;
for ($i = 0; $i < 5; $i++) {
    $p = false; $k = null; $r = null;
    repl_request($CAP, $store1, $p, $k, $r);
    $seq[] = $p; $keyUsed = $k;
}
$s1 = store_load($store1);
$case1Limited = $seq === [true, true, true, false, false];
out('REPL_CASE1_VALID_COUNTED_LIMITED_AFTER_THRESHOLD', $case1Limited);
out('REPL_CASE1_XFF_WINS_OVER_REMOTE', $keyUsed === playground_ip_to_a_64_subnet('203.0.113.10'));
out('REPL_CASE1_STORE_KEY_CREATED', array_key_exists(playground_ip_to_a_64_subnet('203.0.113.10'), $s1));
out('REPL_CASE1_STORE_EXHAUSTED_ZERO', ($s1[playground_ip_to_a_64_subnet('203.0.113.10')] ?? -1) === 0);

// Case 2: malformed XFF -> fail-open even with the valid bucket exhausted.
$before = store_load($store1);
set_server('not-an-ip', '198.51.100.1');
$p = false; $k = null; $r = null;
repl_request($CAP, $store1, $p, $k, $r);
$after = store_load($store1);
out('REPL_CASE2_MALFORMED_RETURNS_FALSE', $r === false);
out('REPL_CASE2_MALFORMED_FAIL_OPEN_PROCEEDS', $p === true);
out('REPL_CASE2_MALFORMED_STORE_UNCHANGED', $before === $after);
out('REPL_CASE2_MALFORMED_NO_COUNTER_KEY', !array_key_exists('not-an-ip', $after) && count($after) === 1);

$allInvalidFailOpen = true;
foreach (['not-an-ip', '1.2.3.4, 203.0.113.10', '1.2.3.4:12345', '   ', '999.1.1.1'] as $bad) {
    set_server($bad, '198.51.100.1');
    $p = false; $k = null; $r = null;
    repl_request($CAP, $store1, $p, $k, $r);
    if (!($r === false && $p === true)) $allInvalidFailOpen = false;
}
out('REPL_CASE2_ALL_INVALID_FORMS_FAIL_OPEN', $allInvalidFailOpen);
out('REPL_CASE2_STORE_STILL_SINGLE_KEY', count(store_load($store1)) === 1);

// Case 3: rotating valid XFF IPs -> each gets a fresh bucket, never limited.
$store3 = fresh_store();
$rotSeq = [];
for ($i = 1; $i <= 10; $i++) {
    set_server('203.0.113.' . $i, '198.51.100.1');
    $p = false; $k = null; $r = null;
    repl_request($CAP, $store3, $p, $k, $r);
    $rotSeq[] = $p;
}
out('REPL_CASE3_ROTATING_NEVER_LIMITED', $rotSeq === array_fill(0, 10, true));
out('REPL_CASE3_ROTATING_DISTINCT_KEYS', count(store_load($store3)) === 10);
out('REPL_CASE3_ROTATION_BYPASS', $rotSeq === array_fill(0, 10, true) && 10 > $CAP);

// Boundary: IPv6 rotation inside one /64 shares a bucket (real subnet fn).
$store3b = fresh_store();
$v6Seq = [];
foreach (['2001:db8:aaaa:bbbb::1', '2001:db8:aaaa:bbbb::2', '2001:db8:aaaa:bbbb::3', '2001:db8:aaaa:bbbb::4'] as $v6) {
    set_server($v6, '198.51.100.1');
    $p = false; $k = null; $r = null;
    repl_request($CAP, $store3b, $p, $k, $r);
    $v6Seq[] = $p;
}
out('REPL_CASE3_IPV6_SAME64_ROTATION_LIMITED', $v6Seq === [true, true, true, false]);
out('REPL_CASE3_IPV6_SAME64_SINGLE_KEY', count(store_load($store3b)) === 1);

// Case 4: missing XFF -> fallback key is REMOTE_ADDR subnet, same bucket.
$store4 = fresh_store();
$fbSeq = []; $fbKey = null;
for ($i = 0; $i < 4; $i++) {
    set_server(null, '203.0.113.10');
    $p = false; $k = null; $r = null;
    repl_request($CAP, $store4, $p, $k, $r);
    $fbSeq[] = $p; $fbKey = $k;
}
out('REPL_CASE4_MISSING_XFF_LIMITED_AFTER_THRESHOLD', $fbSeq === [true, true, true, false]);
out('REPL_CASE4_FALLBACK_KEY_EQUALS_REMOTE_SUBNET', $fbKey === playground_ip_to_a_64_subnet('203.0.113.10'));
// Explicit XFF with same IP now shares the (exhausted) fallback bucket.
set_server('203.0.113.10', '198.51.100.1');
$p = true; $k = null; $r = null;
repl_request($CAP, $store4, $p, $k, $r);
out('REPL_CASE4_EXPLICIT_XFF_SHARES_FALLBACK_BUCKET', $p === false && $k === $fbKey);

foreach ([$store1, $store3, $store3b, $store4] as $f) @unlink($f);

// ---------- Summary booleans ----------
out('P2_REAL_MALFORMED_FAIL_OPEN', $realMalformedReturnFalse && $realMalformedContinued && $realMalformedNo429);
out('P2_VALID_LIMITED_AFTER_THRESHOLD_REPL', $case1Limited);
out('P2_ROTATION_NEVER_REACHES_LIMIT_REPL', $rotSeq === array_fill(0, 10, true));
out('P2_MISSING_XFF_FALLBACK_KEY_REPL', $fbSeq === [true, true, true, false] && $fbKey === playground_ip_to_a_64_subnet('203.0.113.10'));
echo "AGENT257_RESULT HARNESS_DONE=true\n";
