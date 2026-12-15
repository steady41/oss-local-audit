<?php
// Agent247 P1: standalone harness for url_validate_and_resolve().
// No fetch is performed by the function under test (pure validate+resolve).
// Prints booleans only (AGENT247_RESULT lines).
$functionsFile = $argv[1] ?? '';
if ($functionsFile === '' || !is_file($functionsFile)) {
    echo "AGENT247_RESULT P1_HARNESS_FUNCTIONS_FILE_PRESENT=false\n";
    exit(2);
}
echo "AGENT247_RESULT P1_HARNESS_FUNCTIONS_FILE_PRESENT=true\n";
require $functionsFile;

function agent247_p1_case($prefix, $label, $url, $httpHost, $serverAddr, $resolver) {
    $_SERVER['HTTP_HOST'] = $httpHost;
    $_SERVER['SERVER_ADDR'] = $serverAddr;
    $allowed = false;
    $category = 'other';
    $resolvedIp = '';
    try {
        if ($resolver === null) {
            $r = url_validate_and_resolve($url);
        } else {
            $r = url_validate_and_resolve($url, $resolver);
        }
        $allowed = true;
        $category = 'allowed';
        $resolvedIp = $r['ip'] ?? '';
    } catch (CorsProxyException $e) {
        $msg = $e->getMessage();
        if (strpos($msg, 'cannot target the CORS proxy host') !== false) {
            $category = 'selftarget';
        } elseif (strpos($msg, 'Private IPs are forbidden') !== false) {
            $category = 'private';
        } elseif (strpos($msg, 'could not be resolved') !== false) {
            $category = 'unresolved';
        } else {
            $category = 'other';
        }
    } catch (Throwable $e) {
        $category = 'other';
    }
    $passedString = ($category !== 'selftarget');
    echo "AGENT247_RESULT {$prefix}_{$label}_ALLOWED=" . ($allowed ? 'true' : 'false') . "\n";
    echo "AGENT247_RESULT {$prefix}_{$label}_PASSED_STRING_SELF_CHECK=" . ($passedString ? 'true' : 'false') . "\n";
    echo "AGENT247_RESULT {$prefix}_{$label}_REASON_CATEGORY={$category}\n";
    return [$allowed, $passedString, $category, $resolvedIp];
}

// ---- Literal task mode: /etc/hosts alias zzagent247.local -> 127.0.0.1,
// SERVER_ADDR=127.0.0.1, default resolver (reads /etc/hosts).
$aliasIps = @gethostbynamel('zzagent247.local');
echo "AGENT247_RESULT P1_LITERAL_ALIAS_RESOLVES=" . (is_array($aliasIps) && in_array('127.0.0.1', $aliasIps, true) ? 'true' : 'false') . "\n";
$exIps = @gethostbynamel('example.com');
echo "AGENT247_RESULT P1_LITERAL_EXAMPLE_RESOLVES_PUBLIC=" . (is_array($exIps) && count($exIps) > 0 && !IpUtils::isPrivateIp($exIps[0]) ? 'true' : 'false') . "\n";

agent247_p1_case('P1L', 'ALIAS', 'http://zzagent247.local:8711/marker', '127.0.0.1', '127.0.0.1', null);
agent247_p1_case('P1L', 'HOSTPORT', 'http://zzagent247.local:8711/marker', '127.0.0.1:8443', '127.0.0.1', null);
agent247_p1_case('P1L', 'HOSTPORT_IP_TARGET', 'http://127.0.0.1:8711/marker', '127.0.0.1:8443', '127.0.0.1', null);
agent247_p1_case('P1L', 'HOSTPORT_NOPORT_TARGET', 'http://zzagent247.local/marker', 'zzagent247.local:8443', '127.0.0.1', null);
agent247_p1_case('P1L', 'DIRECT_IP_CONTROL', 'http://127.0.0.1:8711/marker', '127.0.0.1', '127.0.0.1', null);
agent247_p1_case('P1L', 'PUBLIC_CONTROL', 'http://example.com/', '127.0.0.1', '127.0.0.1', null);

// Marker fixture is localhost-only; the function above never fetches.
// (Workflow starts php -S 127.0.0.1:8711 and health-checks it separately.)

// ---- Prod-shaped stub mode (Agent236 probe conditions):
// SERVER_ADDR is the proxy's own PUBLIC IP; alias resolves to it.
$stub = function ($host) {
    if ($host === 'alias-to-proxy.example.com') return ['93.184.216.34'];
    if ($host === 'zzagent247.local') return ['93.184.216.34'];
    if ($host === 'cors-proxy.example.com') return ['93.184.216.34'];
    if ($host === '93.184.216.34') return ['93.184.216.34'];
    return ['8.8.8.8'];
};
agent247_p1_case('P1S', 'ALIAS', 'https://alias-to-proxy.example.com/cors-proxy.php/https://example.com/', 'cors-proxy.example.com', '93.184.216.34', $stub);
agent247_p1_case('P1S', 'ALIAS_LOCAL_NAME', 'https://zzagent247.local/cors-proxy.php/https://example.com/', 'cors-proxy.example.com', '93.184.216.34', $stub);
agent247_p1_case('P1S', 'HOSTPORT', 'https://cors-proxy.example.com/cors-proxy.php/https://example.com/', 'cors-proxy.example.com:443', '93.184.216.34', $stub);
agent247_p1_case('P1S', 'HOSTPORT_8443', 'https://cors-proxy.example.com:443/cors-proxy.php/x', 'cors-proxy.example.com:8443', '93.184.216.34', $stub);
agent247_p1_case('P1S', 'EXACT_NAME_CONTROL', 'https://cors-proxy.example.com/cors-proxy.php/https://example.com/', 'cors-proxy.example.com', '93.184.216.34', $stub);
agent247_p1_case('P1S', 'DIRECT_IP_CONTROL', 'https://93.184.216.34/cors-proxy.php/https://example.com/', 'cors-proxy.example.com', '93.184.216.34', $stub);
agent247_p1_case('P1S', 'PUBLIC_CONTROL', 'https://example.com/', 'cors-proxy.example.com', '93.184.216.34', $stub);
echo "AGENT247_RESULT P1_HARNESS_COMPLETED=true\n";
