import type { Contact, EmailContent } from '@/types'

const placeholder = (name: string) => new RegExp(`\\{\\{\\s*${name}\\s*(\\|[^{}]*)?\\}\\}`, 'gi')
const greeting = /^\s*(hello|hi|hey|dear|hola|estimad[oa]|olá|oi)\b[^\n]{0,40}$/i

const matches = (content: EmailContent, name: string) => placeholder(name).test(`${content.subject}\n${content.html}`)

export const usesFullName = (content: EmailContent) => matches(content, 'name')
export const usesFirstName = (content: EmailContent) => matches(content, 'first[\\s_-]*name')

/** Turns {{Name}} into {{First Name}}, keeping any fallback. */
export const toFirstName = (text: string) => text.replace(placeholder('name'), '{{First Name$1}}')

/** Starts the email with the contact's first name, in place of a greeting that's already there. */
export function withGreeting(html: string): string {
  const body = new DOMParser().parseFromString(html, 'text/html').body
  const first = body.firstElementChild
  const word = first?.querySelector('br') ? undefined : first?.textContent?.match(greeting)?.[1]
  const line = document.createElement('p')
  const english = !word || /^(hello|hi|hey|dear)$/i.test(word)
  line.textContent = `${word ?? 'Hello'} {{First Name${english ? '|there' : ''}}},`
  if (word) first!.replaceWith(line)
  else body.prepend(line)
  return body.innerHTML
}

/** The contact with a corrected first name, for previews and sending. */
export function withFirstName(contact: Contact, name: string | undefined): Contact {
  if (name === undefined) return contact
  const key = Object.keys(contact.values).find((title) => /^first[\s_-]*name$/i.test(title)) ?? 'First Name'
  return { ...contact, first_name: name.trim(), values: { ...contact.values, [key]: name.trim() } }
}
