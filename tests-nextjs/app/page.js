import { Suspense } from 'react'
import { headers } from 'next/headers'

// USECACHE fixture (from agent4-vercel, JS port of its TS page):
// 'use cache: private' function reads x-forwarded-host / x-tenant-custom /
// user-agent via headers() and returns them plus Date.now().
// T= distinguishes fresh vs cached fills.
async function getTenant() {
  'use cache: private'
  const h = await headers()
  const xfh = h.get('x-forwarded-host') ?? '(none)'
  const custom = h.get('x-tenant-custom') ?? '(none)'
  const ua = h.get('user-agent') ?? '(none)'
  return `XFH=${xfh} CUSTOM=${custom} UA=${ua} T=${Date.now()}`
}

async function Inner() {
  const v = await getTenant()
  return <p id="v">{v}</p>
}

export default function Page() {
  return (
    <main>
      <Suspense fallback={null}>
        <Inner />
      </Suspense>
    </main>
  )
}
