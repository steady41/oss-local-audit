import { cookies } from 'next/headers'
import { redirect } from 'next/navigation'

// NEXT-CSRF fixture (verbatim logic from agent15-vercel fixture):
// Server Action reads benign cookie csrf-probe, sets action-ran marker
// and redirects to /done.
export default function Home() {
  async function act(formData) {
    'use server'
    const c = await cookies()
    const probe = (c.get('csrf-probe') && c.get('csrf-probe').value) || 'none'
    c.set('action-ran', 'YES-' + probe, { path: '/' })
    redirect('/done')
  }
  return (
    <main>
      <h1>CSRF fixture</h1>
      <form action={act}>
        <button type="submit">go</button>
      </form>
    </main>
  )
}
