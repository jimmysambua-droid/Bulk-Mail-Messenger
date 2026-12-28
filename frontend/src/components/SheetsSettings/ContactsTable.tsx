import { Ban, Undo2 } from 'lucide-react'
import { IconButton } from '@/components/common'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import type { Contact } from '@/types'
import { cn } from '@/utils/cn'

export const canSelect = (contact: Contact) => contact.eligibility === 'eligible' || contact.eligibility === 'already_sent'

interface Props {
  contacts: Contact[]
  selected: Set<number>
  /** The contact shown in the email preview. */
  previewRow: number | null
  firstName: (contact: Contact) => string
  onFirstName: (contact: Contact, name: string) => void
  onPreviewRow: (row: number) => void
  onToggle: (row: number) => void
  onToggleAll: () => void
  onOptOut: (contact: Contact, optedOut: boolean) => void
}

export function ContactsTable({
  contacts,
  selected,
  previewRow,
  firstName,
  onFirstName,
  onPreviewRow,
  onToggle,
  onToggleAll,
  onOptOut,
}: Props) {
  const selectable = contacts.filter(canSelect)
  const chosen = selectable.filter((contact) => selected.has(contact.row)).length
  const all = selectable.length > 0 && chosen === selectable.length

  return (
    <div className="scroll-thin overflow-x-auto rounded-md border lg:min-h-0 lg:overflow-y-auto">
      <table className="w-full min-w-[520px] table-fixed border-collapse text-left">
        <thead className="sticky top-0 z-10 bg-muted text-xs text-muted-foreground shadow-[inset_0_-1px_0_var(--border)]">
          <tr className="[&>th]:px-2 [&>th]:py-2 [&>th]:font-medium">
            <th className="w-10 pl-3!">
              <Checkbox
                aria-label="Select everyone who can be emailed"
                checked={all ? true : chosen > 0 ? 'indeterminate' : false}
                disabled={selectable.length === 0}
                onCheckedChange={onToggleAll}
              />
            </th>
            <th className="w-10">Row</th>
            <th>Contact</th>
            <th className="w-36">First name</th>
            <th className="w-40">Will send?</th>
            <th className="w-11" />
          </tr>
        </thead>
        <tbody>
          {contacts.map((contact) => {
            const checked = selected.has(contact.row)
            const label = contact.name || contact.email || `row ${contact.row}`
            return (
              <tr
                key={contact.row}
                className={cn(
                  'border-b border-[#efefef] last:border-0 [&>td]:px-2 [&>td]:py-1.5',
                  contact.row === previewRow && 'bg-accent',
                  !canSelect(contact) && 'text-muted-foreground',
                )}
              >
                <td className="pl-3!">
                  <Checkbox
                    aria-label={`Send to ${label}`}
                    checked={checked}
                    disabled={!canSelect(contact)}
                    onCheckedChange={() => onToggle(contact.row)}
                  />
                </td>
                <td className="text-muted-foreground tabular-nums">{contact.row}</td>
                <td>
                  <button
                    type="button"
                    title={`${contact.name}\n${contact.email}`.trim()}
                    aria-label={`Preview the email for ${label}`}
                    className="block w-full rounded-sm text-left outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    onClick={() => onPreviewRow(contact.row)}
                  >
                    <span className="block truncate font-medium">{contact.name || '—'}</span>
                    <span className="block truncate text-xs text-muted-foreground">{contact.email || 'No email address'}</span>
                  </button>
                </td>
                <td>
                  {canSelect(contact) ? (
                    <Input
                      aria-label={`First name for ${label}`}
                      className="h-8 bg-background px-2"
                      placeholder="Not found"
                      maxLength={100}
                      value={firstName(contact)}
                      onFocus={() => onPreviewRow(contact.row)}
                      onChange={(event) => onFirstName(contact, event.target.value)}
                    />
                  ) : (
                    <span className="block truncate px-2">{firstName(contact) || '—'}</span>
                  )}
                </td>
                <td>
                  <Verdict contact={contact} checked={checked} />
                  {contact.status && (
                    <span className="block truncate text-xs text-muted-foreground" title={contact.status}>
                      {contact.status}
                    </span>
                  )}
                </td>
                <td>
                  {contact.eligibility === 'opted_out' && contact.status_kind !== 'opted_out' ? (
                    <IconButton label="Allow sending again" icon={Undo2} onClick={() => onOptOut(contact, false)} />
                  ) : (
                    canSelect(contact) && (
                      <IconButton
                        label="Never email this contact"
                        icon={Ban}
                        className="text-muted-foreground"
                        onClick={() => onOptOut(contact, true)}
                      />
                    )
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function Verdict({ contact, checked }: { contact: Contact; checked: boolean }) {
  if (contact.eligibility === 'already_sent') {
    return checked ? <span className="text-warning">Yes, again</span> : <span>No: already emailed</span>
  }
  if (contact.eligibility !== 'eligible') return <span>No: {contact.reason}</span>
  if (!checked) return <span className="text-muted-foreground">Not selected</span>
  return (
    <span className="text-success">
      Yes{contact.status_kind === 'note' && <span className="text-warning"> · has a note</span>}
    </span>
  )
}
