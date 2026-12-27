import { FilePenLine, Inbox, MailX, Send, Trash2 } from 'lucide-react'
import type { Folder, FolderId } from '@/types'
import { cn } from '@/utils/cn'

export const folders = [
  { id: 'inbox', name: 'Inbox', icon: Inbox },
  { id: 'drafts', name: 'Drafts', icon: FilePenLine },
  { id: 'sent', name: 'Sent Items', icon: Send },
  { id: 'deleted', name: 'Deleted Items', icon: Trash2 },
  { id: 'junk', name: 'Junk Email', icon: MailX },
] as const

export const folderName = (id: FolderId) => folders.find((folder) => folder.id === id)!.name

interface Props {
  counts: Folder[]
  selected: FolderId
  onSelect: (folder: FolderId) => void
}

export function Sidebar({ counts, selected, onSelect }: Props) {
  return (
    <nav aria-label="Mail folders" className="w-[212px] shrink-0 border-r bg-canvas p-2 max-lg:w-14">
      <ul className="grid gap-0.5">
        {folders.map(({ id, name, icon: Icon }) => {
          const folder = counts.find((item) => item.id === id)
          // Drafts show how many there are; other folders show what's unread.
          const count = id === 'drafts' ? folder?.total : id === 'sent' ? 0 : folder?.unread
          const active = id === selected
          return (
            <li key={id}>
              <button
                type="button"
                title={name}
                aria-current={active ? 'page' : undefined}
                onClick={() => onSelect(id)}
                className={cn(
                  'relative flex h-9 w-full items-center gap-3 rounded-md px-3 text-left transition-colors outline-none hover:bg-[#e6e6e6] focus-visible:ring-2 focus-visible:ring-ring',
                  active && 'bg-selected font-semibold hover:bg-selected',
                )}
              >
                <Icon className={cn('size-[18px] shrink-0', active ? 'text-primary' : 'text-muted-foreground')} />
                <span className="flex-1 truncate max-lg:sr-only">{name}</span>
                {!!count && (
                  <span className="text-xs font-semibold text-primary max-lg:absolute max-lg:top-0.5 max-lg:right-1">
                    {count}
                  </span>
                )}
              </button>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
