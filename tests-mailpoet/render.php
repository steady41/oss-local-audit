<?php
// GA5 render (wp-cli eval-file): block-email personalization with cf token.
// Creates a draft NewsletterEntity whose subject carries the token, then renders
// templates in body / title-attribute / href contexts through, in order:
//  1) WooCommerce Email Editor Personalizer (the real send/preview engine)
//  2) Woo HTML_Tag_Processor (admin listing subject path, NewslettersResponseBuilder)
//  3) MailPoet Subscriber::getCustomField direct callback (raw layer, for contrast)
// Output: results/render.txt (small, markers only).
$root = getenv('RESULTS_DIR') ?: 'results';
$setup = json_decode(file_get_contents($root . '/setup.json'), true);
$cfId = (int)$setup['cf_id'];
$token = "[mailpoet/subscriber-cf-$cfId]";
$comment = "<!--$token-->";
$container = \MailPoet\DI\ContainerWrapper::getInstance();
$em = $container->get(\MailPoetVendor\Doctrine\ORM\EntityManager::class);

$out = [];
$out[] = "GA5_RENDER token=$token cf_id=$cfId woo_engine_class=" .
  (class_exists('\Automattic\WooCommerce\EmailEditor\Engine\Personalizer') ? 'yes' : 'no') .
  " html_processor=" .
  (class_exists('\Automattic\WooCommerce\EmailEditor\Engine\PersonalizationTags\HTML_Tag_Processor') ? 'yes' : 'no');

// Persist a draft newsletter carrying the token in its subject (admin preview path input).
$newsletter = new \MailPoet\Entities\NewsletterEntity();
$newsletter->setSubject("GA5SUBJ $comment");
$newsletter->setPreheader('');
$newsletter->setType(\MailPoet\Entities\NewsletterEntity::TYPE_STANDARD);
$newsletter->setStatus(\MailPoet\Entities\NewsletterEntity::STATUS_DRAFT);
$newsletter->setSenderName('GA5');
$newsletter->setSenderAddress('ga5sender@example.local');
$newsletter->setHash(bin2hex(random_bytes(16)));
$newsletter->setBody([]);
$em->persist($newsletter);
$em->flush();
$nlId = (int)$newsletter->getId();
$out[] = "newsletter_id=$nlId subject_template=GA5SUBJ $comment";

$templates = [
  'body'  => "<p>GA5BODY $comment</p>",
  'title' => '<p title="GA5TITLE ' . $comment . '">x</p>',
  'href_embedded' => '<a href="https://example.com/?u=' . $comment . '">x</a>',
  'href_start'    => '<a href="' . $comment . '">x</a>',
  'title_elem'    => "<title>GA5TITLE $comment</title>",
  'heading'       => "<h1>GA5HEAD $comment</h1>",
];
$subjectTemplate = "GA5SUBJ $comment";

$subscribers = [
  'm1' => 'ga5m1@example.local',
  'm2' => 'ga5m2@example.local',
];

// Direct MailPoet callback (raw layer)
try {
  $svc = $container->get(\MailPoet\EmailEditor\Integrations\MailPoet\PersonalizationTags\Subscriber::class);
  foreach ($subscribers as $k => $email) {
    $raw = $svc->getCustomField($cfId, ['recipient_email' => $email]);
    $out[] = "[$k] RAW_CALLBACK(to=$email) " . var_export($raw, true);
  }
} catch (\Throwable $e) {
  $out[] = "RAW_CALLBACK_ERROR " . get_class($e) . ': ' . substr($e->getMessage(), 0, 300);
}

// Woo Personalizer (real engine: set_context + personalize_content HTML/TEXT)
$personalizer = null;
try {
  if (class_exists('\Automattic\WooCommerce\EmailEditor\Email_Editor_Container')) {
    $personalizer = \Automattic\WooCommerce\EmailEditor\Email_Editor_Container::container()->get(
      \Automattic\WooCommerce\EmailEditor\Engine\Personalizer::class
    );
  }
} catch (\Throwable $e) {
  $out[] = "PERSONALIZER_GET_ERROR " . get_class($e) . ': ' . substr($e->getMessage(), 0, 300);
}
if ($personalizer) {
  $P = \Automattic\WooCommerce\EmailEditor\Engine\Personalizer::class;
  foreach ($subscribers as $k => $email) {
    try {
      $personalizer->set_context(['recipient_email' => $email, 'newsletter_id' => $nlId, 'queue_id' => 0, 'is_preview' => true]);
      foreach ($templates as $ctx => $tpl) {
        $rendered = $personalizer->personalize_content($tpl, $P::RENDERING_CONTEXT_HTML);
        $out[] = "[$k] PERSONALIZER_HTML ctx=$ctx out=" . var_export((string)$rendered, true);
      }
      $subj = $personalizer->personalize_content($subjectTemplate, $P::RENDERING_CONTEXT_TEXT);
      $out[] = "[$k] PERSONALIZER_TEXT ctx=subject out=" . var_export((string)$subj, true);
    } catch (\Throwable $e) {
      $out[] = "[$k] PERSONALIZER_ERROR " . get_class($e) . ': ' . substr($e->getMessage(), 0, 300);
    }
  }
} else {
  $out[] = "PERSONALIZER unavailable (container/class missing)";
}

// NewslettersResponseBuilder listing path (HTML_Tag_Processor over subject; admin list/preview listing)
try {
  $builder = $container->get(\MailPoet\API\JSON\ResponseBuilders\NewslettersResponseBuilder::class);
  $listing = $builder->buildForListing([$newsletter]);
  $out[] = "LISTING_SUBJECT " . var_export($listing[0]['subject'] ?? null, true);
} catch (\Throwable $e) {
  $out[] = "LISTING_ERROR " . get_class($e) . ': ' . substr($e->getMessage(), 0, 300);
}

file_put_contents($root . '/render.txt', implode("\n", $out) . "\n");
echo implode("\n", $out) . "\n";
