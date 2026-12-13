import { fileURLToPath } from 'node:url';

import { defineConfig } from 'vitest/config';

const r = (p: string) => fileURLToPath(new URL(p, import.meta.url));

export default defineConfig({
  resolve: {
    alias: [
      // Generated (not committed upstream) -> stub with schema enum values.
      { find: /^@documenso\/prisma\/generated\/types$/, replacement: r('./stubs/prisma-generated-types.ts') },
      { find: /^@documenso\/prisma\/types\/document-with-recipient$/, replacement: r('./stubs/empty.ts') },
      // Client constructor module -> controllable mock (test sets implementations).
      { find: /^@documenso\/prisma$/, replacement: r('./stubs/prisma.ts') },
      // Real @prisma/client needs `prisma generate`; enum values are schema literals.
      { find: /^@prisma\/client$/, replacement: r('./stubs/prisma-client.ts') },
      // Upstream absolute import used by constants/app.ts.
      { find: /^@documenso\/lib\/(.*)$/, replacement: r('./src/$1') },
    ],
  },
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
  },
});
