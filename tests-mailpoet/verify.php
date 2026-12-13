<?php
// GA5 verify (wp-cli eval-file): read back stored cf values via MailPoet repositories.
$root = getenv('RESULTS_DIR') ?: 'results';
$setup = json_decode(file_get_contents($root . '/setup.json'), true);
$cfId = (int)$setup['cf_id'];
$container = \MailPoet\DI\ContainerWrapper::getInstance();
$subsRepo = $container->get(\MailPoet\Subscribers\SubscribersRepository::class);
$scfRepo = $container->get(\MailPoet\Subscribers\SubscriberCustomFieldRepository::class);

$ids = [];
$lines = [];
foreach (['ga5m1@example.local', 'ga5m2@example.local', 'ga5m3@example.local', 'ga5m4@example.local'] as $email) {
  $sub = $subsRepo->findOneBy(['email' => $email]);
  if (!$sub) {
    $lines[] = "MISSING email=$email";
    continue;
  }
  $ids[$email] = (int)$sub->getId();
  $scf = $scfRepo->findOneBy(['subscriber' => $sub, 'customField' => $cfId]);
  $lines[] = "id={$sub->getId()} status={$sub->getStatus()} email=$email cf_id=$cfId value=" .
    var_export($scf ? $scf->getValue() : null, true);
}
file_put_contents($root . '/ids.json', json_encode($ids, JSON_PRETTY_PRINT));
file_put_contents($root . '/db-verify.txt', implode("\n", $lines) . "\n");
echo implode("\n", $lines) . "\n";
