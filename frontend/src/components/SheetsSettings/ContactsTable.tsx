import { Ban, Undo2 } from 'lucide-react'
import { IconButton } from '@/components/common'
import { Checkbox } from '@/components/ui/checkbox'
import type { Contact } from '@/types'
import { cn } from '@/utils/cn'

export const canSelect = (contact: Contact) => contact.eligibility === 'eligible' || contact.eligibility === 'already_sent'

interface Props {
  contacts: Contact[]
  selected: Set<number>
  onToggle: (row: number) => void
  onToggleAll: () => void
  onOptOut: (contact: Contact, optedOut: boolean) => void
}

export function ContactsTable({ contacts, selected, onToggle, onToggleAll, onOptOut }: Props) {
  const eligible = contacts.filter((contact) => contact.eligibility === 'eligible')
  const chosen = eligible.filter((contact) => selected.has(contact.row)).length
  const all = eligible.length > 0 && chosen === eligible.length

  return (
    <div className="scroll-thin max-h-[420px] overflow-auto rounded-md border">
      <table className="w-full border-collapse text-left">
        <thead className="sticky top-0 z-10 bg-muted text-xs text-muted-foreground shadow-[inset_0_-1px_0_var(--border)]">
          <tr className="[&>th]:px-3 [&>th]:py-2 [&>th]:font-medium">
            <th className="w-10">
              <Checkbox
                aria-label="Select all eligible contacts"
                checked={all ? true : chosen > 0 ? 'indeterminate' : false}
                disabled={eligible.length === 0}
                onCheckedChange={onToggleAll}
              />
            </th>
            <th className="w-12">Row</th>
            <th>Name</th>
            <th>Email</th>
            <th>Status in sheet</th>
            <th>Will send?</th>
            <th className="w-10" />
          </tr>
        </thead>
        <tbody>
          {contacts.map((contact) => {
            const checked = selected.has(contact.row)
            return (
              <tr
                key={contact.row}
                className={cn('border-b border-[#efefef] last:border-0 [&>td]:px-3 [&>td]:py-1.5', !canSelect(contact) && 'text-muted-foreground')}
              >
                <td>
                  <Checkbox
                    aria-label={`Send to ${contact.name || contact.email || `row ${contact.row}`}`}
                    checked={checked}
                    disabled={!canSelect(contact)}
                    onCheckedChange={() => onToggle(contact.row)}
                  />
                </td>
                <td className="text-muted-foreground tabular-nums">{contact.row}</td>
                <td className="max-w-40 truncate" title={contact.name}>
                  {contact.name || '—'}
                </td>
                <td className="max-w-56 truncate" title={contact.email}>
                  {contact.email || '—'}
                </td>
                <td className="max-w-52 truncate" title={contact.status}>
                  {contact.status || '—'}
                </td>
                <td className="whitespace-nowrap">
                  <Verdict contact={contact} checked={checked} />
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
