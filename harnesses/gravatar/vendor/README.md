# Vendored Gravatar Hovercards SDK sources (verbatim)

Provenance — copied **verbatim, unedited** from a local clone of
`Automattic/gravatar` (repo root `gravatar-src/`):

- Clone commit: `f814ff0532486994b1184cabfe117b8eb1d270c6`
- Package: `web/packages/hovercards`, `@gravatar-com/hovercards` `0.17.0`
- Files: `src/core.ts`, `src/sanitizer.ts`, `src/i18n.ts`,
  `src/add-query-arg.ts`, `src/assign-position.ts`, `src/index.ts`
  (`style.scss` is not imported by `core.ts` and is not needed here.)
- License of upstream repo: GPL-2.0-or-later (see upstream `package.json`).

Entry point: `src/index.ts` re-exports the default `Hovercards` class from
`src/core.ts`. Relevant API:

- `Hovercards.createHovercard(profileData, options?)` — static, renders a
  hovercard from camelCase `ProfileData` (core.ts `ProfileData` interface).
- `new Hovercards({...}).attach(target)` — fetch path: on hover it fetches
  `https://api.gravatar.com/v3/profiles/{hash}?source=hovercard`, maps
  snake_case API fields (`verified_accounts`, `contact_info`, `payments`,
  `display_name`, ...) to `ProfileData`, then calls `createHovercard`.

This harness build therefore tests **this vendored clone**, not necessarily
any deployed/production Gravatar bundle (see agent14 note caveats).

## Build (CI does this; bundle is generated, not committed)

The SDK entry is TypeScript, so CI bundles it with esbuild via npx:

```sh
npx -y esbuild@0.25.0 harnesses/gravatar/vendor/index.ts --bundle \
  --format=esm --platform=browser \
  --outfile=harnesses/gravatar/hovercards.bundle.mjs
```

`core.ts` captures `const dc = document` at module load, so the harness
installs jsdom globals before importing the bundle. No other dependencies
(no React, no DOMPurify needed — the SDK bundles its own `sanitizer.ts`).
