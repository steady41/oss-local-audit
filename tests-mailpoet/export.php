<?php
// GA5 export (wp-cli eval-file): subscribers CSV via MailPoet Export model
// (same construction as integration ExportTest / ImportExport::processExport).
$root = getenv('RESULTS_DIR') ?: 'results';
$setup = json_decode(file_get_contents($root . '/setup.json'), true);
$container = \MailPoet\DI\ContainerWrapper::getInstance();
wp_set_current_user(1); // wp-cli already runs as nobody; export needs a user context in places

$data = [
  'export_format_option' => 'csv',
  'segments' => [(string)$setup['segment_id']],
  'subscriber_fields' => ['email', (string)$setup['cf_id']],
];
$export = new \MailPoet\Subscribers\ImportExport\Export\Export(
  $container->get(\MailPoet\CustomFields\CustomFieldsRepository::class),
  $container->get(\MailPoet\Subscribers\ImportExport\ImportExportRepository::class),
  $container->get(\MailPoet\Segments\SegmentsRepository::class),
  $container->get(\MailPoet\WP\Functions::class),
  $data
);
$result = $export->process();
$file = $export->exportFile;
copy($file, $root . '/export.csv');
$bytes = file_get_contents($root . '/export.csv', false, null, 0, 4000);
echo "export_total={$result['totalExported']} file=" . basename($file) . "\n";
echo "first_bytes_hex=" . bin2hex(substr($bytes, 0, 3)) . " (EFBBBF=BOM expected)\n";
foreach (explode("\n", $bytes) as $line) {
  if (strpos($line, 'ZZGA5') !== false) {
    echo "ROW " . var_export($line, true) . "\n";
  }
}
