<?php
// GA5 setup (wp-cli eval-file): create list + text custom field + form, disable
// signup confirmation + captcha type, emit internal results/setup.json.
// Test-harness only; runs on the ephemeral loopback CI instance.
$root = getenv('RESULTS_DIR') ?: 'results';
@mkdir($root, 0777, true);

$container = \MailPoet\DI\ContainerWrapper::getInstance();

// Settings: no confirmation email (subscribers are 'subscribed' immediately),
// no captcha type (behavioral baseline is waived by the CI mu-plugin).
$settings = $container->get(\MailPoet\Settings\SettingsController::class);
$settings->set('signup_confirmation.enabled', false);
$settings->set('captcha.type', '');

// List (segment)
$segmentsRepo = $container->get(\MailPoet\Segments\SegmentsRepository::class);
$segment = $segmentsRepo->createOrUpdate('GA5 List', 'GA5 local CI list');
$segmentId = (int)$segment->getId();

// Text custom field via MailPoet model repository (same call the DataFactory uses)
$cfRepo = $container->get(\MailPoet\CustomFields\CustomFieldsRepository::class);
$customField = $cfRepo->createOrUpdate([
  'name' => 'GA5 Field',
  'type' => \MailPoet\Entities\CustomFieldEntity::TYPE_TEXT,
  'params' => [],
]);
$cfId = (int)$customField->getId();

// Form with email + the custom field (mirrors tests DataFactories Form::withCustomField)
$form = new \MailPoet\Entities\FormEntity('GA5 Form');
$form->setBody([
  ['type' => 'text', 'id' => 'email', 'name' => 'Email', 'static' => '1',
   'params' => ['label' => 'Email', 'required' => '1']],
  ['type' => 'text', 'id' => (string)$cfId, 'name' => 'GA5 Field',
   'params' => ['label' => 'GA5 Field', 'required' => '0']],
  ['type' => 'submit', 'id' => 'submit', 'name' => 'Submit', 'static' => '1',
   'params' => ['label' => 'Subscribe']],
]);
$form->setSettings([
  'on_success' => 'message',
  'success_message' => 'OK',
  'segments_selected_by' => 'admin',
  'segments' => [$segmentId],
]);
$form->setStatus(\MailPoet\Entities\FormEntity::STATUS_ENABLED);
$formsRepo = $container->get(\MailPoet\Form\FormsRepository::class);
$formsRepo->persist($form);
$formsRepo->flush();
$formId = (int)$form->getId();

// Obfuscated public field names (exactly what the rendered form posts).
$obfuscator = $container->get(\MailPoet\Form\Util\FieldNameObfuscator::class);
$out = [
  'segment_id' => $segmentId,
  'cf_id' => $cfId,
  'form_id' => $formId,
  'fields' => [
    'email' => $obfuscator->obfuscate('email'),
    'segments' => $obfuscator->obfuscate('segments'),
    'cf' => $obfuscator->obfuscate('cf_' . $cfId),
  ],
  'token_hint' => '[mailpoet/subscriber-cf-' . $cfId . ']',
];
file_put_contents($root . '/setup.json', json_encode($out, JSON_PRETTY_PRINT));
echo "GA5_SETUP cf=$cfId form=$formId segment=$segmentId\n";
