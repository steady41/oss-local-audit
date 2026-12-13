# GA5 MailPoet local CI harness

Follow-up to agent36 (custom-field values stored verbatim for every field type;
escaping delegated to the WooCommerce Email Editor engine) and agent49
(personalization-link href resolver is caller-escaped via `esc_url`).

Workflow: `.github/workflows/mailpoet-local.yml` — fresh WordPress + MySQL 8 +
WooCommerce + MailPoet from wordpress.org releases in an ephemeral runner,
loopback PHP server (`127.0.0.1:8911`) only. No prod requests, no accounts,
test addresses `@example.local` only, benign `ZZGA5*` markers only.

## Flow (`run.sh`)

1. `setup.php` (wp-cli eval): `SettingsController` disables signup confirmation
   and captcha type; creates a list, a text custom field
   (`CustomFieldsRepository::createOrUpdate`) and a public form with that field
   (`FormsRepository`). Emits obfuscated public field names (`setup.json`, internal).
2. `subscribe.py`: unauthenticated loopback subscribe via
   `admin-ajax.php?action=mailpoet` (`endpoint=subscribers&method=subscribe`,
   fresh `mailpoet_token` nonce) for markers:
   `ZZGA5<b>M</b>`, `ZZGA5"data-x="1`, `=ZZGA5FORMULA`, ` =ZZGA5FORMULA` (leading-space).
   A CI-only mu-plugin waives the behavioral-signal/throttling filters for the
   rapid loopback subscribes (same approach as upstream integration tests);
   plugin code is not modified.
3. `verify.php`: reads stored values back from `subscriber_custom_field`.
4. `render.php`: creates a draft `NewsletterEntity` with
   `[mailpoet/subscriber-cf-N]` in the subject, then renders body / title-attribute /
   embedded-href / href-start templates through the WooCommerce Email Editor
   `Personalizer` (HTML + TEXT contexts), the admin-listing
   `HTML_Tag_Processor` subject path, and the raw MailPoet callback for contrast.
5. `export.php`: subscribers CSV via the `Export` model; `snippet.py` reports
   raw first bytes / parsed cells for the formula rows (guard `'` vs leading space).
6. `capture-admin.sh`: authenticated curl — subscribers admin page, REST listing
   (`/mailpoet/v1/subscribers`), AJAX subscriber detail per marker.

`snippet.py` classifies each marker per capture as raw / `&lt;`-escaped /
`&quot;`-escaped / `%22`-encoded / absent. `redact.py` builds the uploaded
`artifact/` (markers only; emails, nonces, tokens scrubbed).
