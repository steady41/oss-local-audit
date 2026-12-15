<?php
// Agent247 P4: static trace + URL-construction checks for plugin-proxy.
// plugin-proxy.php is NOT included (it dispatches/dies); templates are
// verified against source text, then replicated exactly in construction.
// Transport checks go only to a localhost fixture logger (127.0.0.1:8712).
// Prints booleans only. GitHub upstream normalization is NOT tested.
$srcFile = $argv[1] ?? '';
$fixturePort = $argv[2] ?? '8712';
$fixtureLog = $argv[3] ?? '';
if ($srcFile === '' || !is_file($srcFile)) {
    echo "AGENT247_RESULT P4_HARNESS_SOURCE_FILE_PRESENT=false\n";
    exit(2);
}
echo "AGENT247_RESULT P4_HARNESS_SOURCE_FILE_PRESENT=true\n";
$src = file_get_contents($srcFile);
$bool = function ($v) { return $v ? 'true' : 'false'; };

// --- Static trace booleans ---
echo "AGENT247_RESULT P4_STATIC_OLDER_BRANCH_WORKFLOWS_SPLICE=" . $bool(strpos($src, 'repos/$organization/$repo/actions/workflows') !== false) . "\n";
echo "AGENT247_RESULT P4_STATIC_OLDER_PR_SPLICE=" . $bool(strpos($src, 'repos/$organization/$repo/pulls/$pr') !== false) . "\n";
echo "AGENT247_RESULT P4_STATIC_BEARER_TOKEN_HEADER_PRESENT=" . $bool(strpos($src, "'Authorization: Bearer '") !== false && strpos($src, 'githubToken') !== false) . "\n";
echo "AGENT247_RESULT P4_STATIC_HARDENED_REPO_REGEX_PRESENT=" . $bool(strpos($src, "preg_match('/\\A[a-zA-Z0-9_.-]+\\z/', \$repo)") !== false) . "\n";
echo "AGENT247_RESULT P4_STATIC_HARDENED_PR_REGEX_PRESENT=" . $bool(strpos($src, "preg_match('/\\A[1-9][0-9]*\\z/', \$pr)") !== false) . "\n";
echo "AGENT247_RESULT P4_STATIC_ORG_ALLOWLIST_PRESENT=" . $bool(strpos($src, 'ALLOWED_ORGS') !== false) . "\n";
echo "AGENT247_RESULT P4_STATIC_GITHUBREQUEST_USES_FILE_GET_CONTENTS=" . $bool(strpos($src, 'file_get_contents($url') !== false) . "\n";
echo "AGENT247_RESULT P4_STATIC_STREAMHTTP_USES_CURL_INIT=" . $bool(strpos($src, 'curl_init($url)') !== false) . "\n";

// Function-body extraction: older branch/PR functions have no repo/pr regex.
function agent247_extract($src, $startMarker, $endMarker) {
    $a = strpos($src, $startMarker);
    if ($a === false) return '';
    $b = strpos($src, $endMarker, $a);
    if ($b === false) return substr($src, $a);
    return substr($src, $a, $b - $a);
}
$branchBody = agent247_extract($src, 'function streamArtifactFromBranch', 'streamFromGithubArtifact');
echo "AGENT247_RESULT P4_STATIC_OLDER_BRANCH_BODY_HAS_REPO_REGEX=" . $bool(preg_match('/preg_match\s*\(.*\$repo/s', $branchBody) === 1) . "\n";
$prBody = agent247_extract($src, 'function streamFromGithubPR', 'streamFromGithubReleases');
echo "AGENT247_RESULT P4_STATIC_OLDER_PR_BODY_HAS_PR_REGEX=" . $bool(preg_match('/preg_match\s*\(.*\$pr/s', $prBody) === 1) . "\n";
$artBody = agent247_extract($src, 'function streamFromGithubArtifact', 'streamFromGithubBranch');
echo "AGENT247_RESULT P4_STATIC_HARDENED_BODY_HAS_REPO_REGEX=" . $bool(preg_match('/preg_match\s*\(.*\$repo/s', $artBody) === 1) . "\n";

// --- URL construction (templates replicated from verified source lines) ---
function agent247_remove_dot_segments($path) {
    // RFC3986 5.2.4 dot-segment removal (for differs boolean only).
    $out = [];
    foreach (explode('/', $path) as $seg) {
        if ($seg === '.') continue;
        if ($seg === '..') { array_pop($out); continue; }
        $out[] = $seg;
    }
    $joined = implode('/', $out);
    if ($path !== '' && $path[0] === '/') $joined = '/' . ltrim($joined, '/');
    return $joined;
}
function agent247_construction_booleans($prefix, $url) {
    $path = parse_url($url, PHP_URL_PATH) ?? '';
    $hasDotDot = preg_match('#/\.\.(/|$)#', $path) === 1 || strpos($path, '/.') !== false && preg_match('#(^|/)\.\.(/|$)#', $path) === 1;
    $hasEncodedSlash = stripos($url, '%2f') !== false;
    $hasQuerySplit = strpos($url, '?') !== false;
    $normalized = agent247_remove_dot_segments($path);
    echo "AGENT247_RESULT {$prefix}_DOTDOT_SEGMENT_IN_PATH=" . ($hasDotDot ? 'true' : 'false') . "\n";
    echo "AGENT247_RESULT {$prefix}_ENCODED_SLASH_PRESERVED=" . ($hasEncodedSlash ? 'true' : 'false') . "\n";
    echo "AGENT247_RESULT {$prefix}_QUERY_CHAR_IN_CONSTRUCTED=" . ($hasQuerySplit ? 'true' : 'false') . "\n";
    echo "AGENT247_RESULT {$prefix}_NORMALIZED_PATH_DIFFERS=" . ($normalized !== $path ? 'true' : 'false') . "\n";
    echo "AGENT247_RESULT {$prefix}_TRAVERSAL_PRESERVED_TO_UPSTREAM_PATH_STRING=" . (($hasDotDot || $hasEncodedSlash || $normalized !== $path) ? 'true' : 'false') . "\n";
}

$org = 'wordpress';
$repos = [
    'R1_DOTDOT' => 'x/../../attacker-org/attacker-repo',
    'R2_TASK_ENCODED' => '../..%2f..',
    'R3_DOTDOT_ONLY' => '../../attacker-org/attacker-repo',
    'R4_QUERY' => '../user/repos?per_page=100',
    'R5_ENCODED_FULL' => '..%2f..%2fattacker-org%2fattacker-repo',
    'R6_CONTROL_NORMAL' => 'normal-repo',
];
foreach ($repos as $label => $repo) {
    // Exact plugin-proxy.php:103 template.
    $url = "https://api.github.com/repos/$org/$repo/actions/workflows";
    agent247_construction_booleans("P4_URL_BRANCH_{$label}", $url);
    // Hardened artifact-route validation (:192) applied to same input as control.
    $hardenedAccepts = preg_match('/\A[a-zA-Z0-9_.-]+\z/', $repo) === 1;
    echo "AGENT247_RESULT P4_URL_BRANCH_{$label}_HARDENED_REGEX_ACCEPTS=" . ($hardenedAccepts ? 'true' : 'false') . "\n";
}
$prs = [
    'PR1_DOTDOT' => '../../user/repos?per_page=100',
    'PR2_EMBEDDED' => '123/../../user/repos',
    'PR3_CONTROL' => '123',
];
foreach ($prs as $label => $pr) {
    // Exact plugin-proxy.php:225 template.
    $url = "https://api.github.com/repos/$org/normal-repo/pulls/$pr";
    agent247_construction_booleans("P4_URL_PR_{$label}", $url);
    $hardenedAccepts = preg_match('/\A[1-9][0-9]*\z/', $pr) === 1;
    echo "AGENT247_RESULT P4_URL_PR_{$label}_HARDENED_REGEX_ACCEPTS=" . ($hardenedAccepts ? 'true' : 'false') . "\n";
}

// --- Localhost transport: PHP stream vs curl wire path (fixture logger) ---
$fixtureReachable = false;
if ($fixtureLog !== '' && is_file($fixtureLog)) {
    $health = @file_get_contents("http://127.0.0.1:$fixturePort/healthcheck");
    $fixtureReachable = ($health !== false);
}
echo "AGENT247_RESULT P4_FIXTURE_REACHABLE=" . ($fixtureReachable ? 'true' : 'false') . "\n";
if ($fixtureReachable) {
    $basePath = '/repos/wordpress/x/../../attacker-org/attacker-repo/actions/workflows';
    // PHP stream (same transport as gitHubRequest).
    $before = is_file($fixtureLog) ? count(file($fixtureLog)) : 0;
    @file_get_contents("http://127.0.0.1:$fixturePort" . $basePath);
    $lines = is_file($fixtureLog) ? file($fixtureLog, FILE_IGNORE_NEW_LINES) : [];
    $streamLine = $lines[$before] ?? '';
    echo "AGENT247_RESULT P4_TRANSPORT_STREAM_RAW_DOTDOT_ON_WIRE=" . (strpos($streamLine, '/x/../../attacker-org/') !== false ? 'true' : 'false') . "\n";
    echo "AGENT247_RESULT P4_TRANSPORT_STREAM_NORMALIZED_ON_WIRE=" . (strpos($streamLine, '/repos/attacker-org/attacker-repo/actions/workflows') !== false && strpos($streamLine, '/../') === false ? 'true' : 'false') . "\n";
    // curl (same transport family as streamHttpResponseOnce).
    $before2 = count($lines);
    $ch = curl_init("http://127.0.0.1:$fixturePort" . $basePath);
    curl_setopt($ch, CURLOPT_RETURNTRANSFER, true);
    curl_setopt($ch, CURLOPT_TIMEOUT, 10);
    curl_exec($ch);
    curl_close($ch);
    $lines2 = is_file($fixtureLog) ? file($fixtureLog, FILE_IGNORE_NEW_LINES) : [];
    $curlLine = $lines2[$before2] ?? '';
    echo "AGENT247_RESULT P4_TRANSPORT_CURL_RAW_DOTDOT_ON_WIRE=" . (strpos($curlLine, '/x/../../attacker-org/') !== false ? 'true' : 'false') . "\n";
    echo "AGENT247_RESULT P4_TRANSPORT_CURL_NORMALIZED_ON_WIRE=" . (strpos($curlLine, '/repos/attacker-org/attacker-repo/actions/workflows') !== false && strpos($curlLine, '/../') === false ? 'true' : 'false') . "\n";
    // Encoded-slash stream variant.
    $before3 = count($lines2);
    @file_get_contents("http://127.0.0.1:$fixturePort/repos/wordpress/..%2f..%2fattacker-org/actions/workflows");
    $lines3 = is_file($fixtureLog) ? file($fixtureLog, FILE_IGNORE_NEW_LINES) : [];
    $encLine = $lines3[$before3] ?? '';
    echo "AGENT247_RESULT P4_TRANSPORT_STREAM_ENCODED_SLASH_ON_WIRE=" . (stripos($encLine, '%2f') !== false ? 'true' : 'false') . "\n";
}
echo "AGENT247_RESULT P4_UPSTREAM_GITHUB_NORMALIZATION_TESTED=false\n";
echo "AGENT247_RESULT P4_HARNESS_COMPLETED=true\n";
