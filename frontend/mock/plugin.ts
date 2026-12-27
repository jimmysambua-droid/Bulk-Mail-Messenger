import { readFileSync } from 'node:fs'
import path from 'node:path'
import type { Plugin } from 'vite'

/** Phase 1 only: answers /api from shared/mock so the interface can be built before the backend. */
const load = (name: string) => JSON.parse(readFileSync(path.resolve(import.meta.dirname, '../../shared/mock', name), 'utf8'))

export function mockApi(): Plugin {
  const mailbox = load('mailbox.json')
  const book = load('contacts.json').worksheets[0].rows as string[][]
  let connected = false
  const person = ([name, email]: string[]) => ({ name, email })
  const messages = mailbox.messages.map((m: any, index: number) => ({
    folder: m.folder,
    other: m.classification === 'other',
    id: `m${index}`,
    subject: m.subject,
    sender: person(m.from),
    to: (m.to ?? [['Alex Morgan', mailbox.account.email]]).map(person),
    cc: (m.cc ?? []).map(person),
    preview: m.html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 120),
    date: new Date(Date.now() - m.minutes_ago * 60_000).toISOString(),
    is_read: !m.unread,
    is_draft: !!m.draft,
    has_attachments: !!m.attachments,
    html: m.html,
    attachments: (m.attachments ?? []).map(([name, content_type, size]: any, i: number) => ({ id: `a${i}`, name, size, content_type })),
  }))
  const signIn = { state: 'idle', error: null }
  const template = {
    subject: 'Potential Opportunity',
    html: '<p>Hello {{Name}},</p><p>I noticed your experience with {{Stack}}.</p>',
    updated_at: null,
  }
  const fill = (text: string) => text.replace('{{Name}}', 'Pablo').replace('{{Stack}}', 'Python')

  return {
    name: 'mock-api',
    configureServer(server) {
      server.middlewares.use('/api', (req, res) => {
        const url = new URL(req.url!, 'http://mock')
        const at = url.pathname
        const reply = (body: unknown, status = 200) => {
          res.statusCode = status
          res.setHeader('Content-Type', 'application/json')
          res.end(JSON.stringify(body))
        }
        const visible = messages.filter((m: any) => m.folder === url.searchParams.get('folder') && !m.other)
        const q = (url.searchParams.get('q') ?? '').toLowerCase()
        if (at === '/outlook/connect') connected = true
        if (at === '/outlook/disconnect') connected = false
        if (at.startsWith('/outlook/connect') || at === '/outlook/disconnect' || at === '/outlook/status')
          return reply({ connected, method: 'oauth', ...mailbox.account, oauth_configured: false, sign_in: signIn, auth_url: null })
        if (at === '/outlook/folders')
          return reply({
            items: ['inbox', 'drafts', 'sent', 'deleted', 'junk'].map((id) => {
              const items = messages.filter((m: any) => m.folder === id && !m.other)
              return { id, name: id, total: items.length, unread: items.filter((m: any) => !m.is_read).length }
            }),
          })
        if (at === '/outlook/messages')
          return reply({ items: visible.filter((m: any) => JSON.stringify(m).toLowerCase().includes(q)), next_cursor: null })
        if (at.startsWith('/outlook/messages/')) return reply(messages.find((m: any) => m.id === at.split('/')[3]) ?? {})
        if (at === '/sheets/status') return reply({ connected: true, email: mailbox.account.email, oauth_configured: true, sign_in: signIn })
        if (at === '/sheets/spreadsheets') return reply({ items: [{ id: 's1', name: 'Engineering candidates', modified: null }] })
        if (at === '/sheets/worksheets')
          return reply({ id: 's1', title: 'Engineering candidates', worksheets: [{ id: 0, title: 'Candidates', row_count: 13 }] })
        if (at === '/sheets/preview')
          return reply({
            title: 'Engineering candidates',
            worksheet: 'Candidates',
            columns: book[0].map((header, index) => ({ index, letter: 'ABCDEFG'[index], header })),
            mapping: { name: 0, email: 1, phone: 2, linkedin: 3, stack: 4, location: 5, status: 6 },
            start_row: 2,
            end_row: 13,
            contacts: book.slice(1).map((row, i) => ({
              row: i + 2,
              name: row[0],
              email: row[1],
              status: row[6],
              status_kind: row[6].startsWith('Met') ? 'note' : 'empty',
              values: Object.fromEntries(book[0].map((header, c) => [header, row[c]])),
              eligibility: !row[1] ? 'missing_email' : row[6].startsWith('Email sent') ? 'already_sent' : 'eligible',
              reason: !row[1] ? 'no email address' : null,
            })),
          })
        if (at === '/sheets/validate')
          return reply({ eligible: 9, skipped: 0, unknown_placeholders: [], empty_placeholders: { Stack: 1 }, daily_remaining: 200, interval_seconds: 30 })
        if (at === '/email/template') return reply(template)
        if (at === '/email/preview') return reply({ subject: template.subject, html: fill(template.html), unknown: [], empty: [] })
        if (at === '/email/events') return res.writeHead(200, { 'Content-Type': 'text/event-stream' }).write(': mock\n\n')
        if (at === '/settings')
          return reply({
            version: '0.1.0', interval_seconds: 30, daily_limit: 200, timezone: 'system', system_timezone: 'Europe/Warsaw',
            microsoft_client_id: '', microsoft_tenant: 'common', google_client_id: '', google_client_secret_set: false, last_source: null,
          })
        reply({ ok: true, id: 'draft' })
      })
    },
  }
}
