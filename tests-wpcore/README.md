# tests-wpcore — WordPress core REST authz matrix (CI, loopback only)

Workflow: `.github/workflows/wp-rest.yml` (`workflow_dispatch` only).
Downloads WordPress core latest from wordpress.org + wp-cli, installs on
PHP 8.3 with a MySQL 8.0 service, seeds published/draft/private/
password-protected posts and media attached to a draft parent, creates
admin/editor/subscriber users, serves `127.0.0.1:8080` inside the runner,
and runs `rest_matrix.py`.

All WP passwords and REST application passwords are generated per-run
inside the runner, masked, and passed only via environment variables.
Nothing secret is committed. The MySQL service root password in the
workflow is a throwaway, runner-local, non-persistent service credential
(the WP database user itself uses a generated password).

`rest_matrix.py` records HTTP status, response field names, and boolean
checks only (e.g. `email_nonempty`, `marker_in_content_rendered`,
`content_protected_is_true`) — never bodies, titles, emails, URLs, or
credentials. Output is uploaded as the `wp-rest-matrix` artifact
(`rest-matrix.json`).
