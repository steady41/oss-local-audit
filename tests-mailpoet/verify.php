<?php
// GA5 verify (wp-cli eval-file): read back stored cf values from DB + ids file.
$root = getenv('RESULTS_DIR') ?: 'results';
$setup = json_decode(file_get_contents($root . '/setup.json'), true);
$cfId = (int)$setup['cf_id'];
$container = \MailPoet\DI\ContainerWrapper::getInstance();
$em = $container->get(\MailPoetVendor\Doctrine\ORM\EntityManager::class);
$conn = $em->getConnection();
$prefix = $conn->getParams()['prefix'] ?? '';
// table name via metadata (prefix + subscriber_custom_field)
$rows = $conn->fetchAllAssociative(
  "SELECT s.id, s.email, s.status, scf.value FROM {$prefix}subscribers s
   LEFT JOIN {$prefix}subscriber_custom_field scf
     ON scf.subscriber_id = s.id AND scf.custom_field_id = ?
   WHERE s.email LIKE 'ga5%' ORDER BY s.id", [$cfId]
);
$ids = [];
$lines = [];
foreach ($rows as $r) {
  $ids[$r['email']] = (int)$r['id'];
  $lines[] = "id={$r['id']} status={$r['status']} email={$r['email']} cf_id=$cfId value=" . var_export($r['value'], true);
}
file_put_contents($root . '/ids.json', json_encode($ids, JSON_PRETTY_PRINT));
file_put_contents($root . '/db-verify.txt', implode("\n", $lines) . "\n");
echo implode("\n", $lines) . "\n";
