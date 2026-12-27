import { ChevronDown, LogOut, PenLine, RefreshCw, Search, Settings, Sheet as SheetIcon, X } from 'lucide-react'
import { Avatar, Logo } from '@/components/common'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import type { OutlookStatus } from '@/types'

interface Props {
  account: OutlookStatus
  query: string
  onQueryChange: (query: string) => void
  onDraft: () => void
  onSheets: () => void
  onSettings: () => void
  onReconnect: () => void
  onDisconnect: () => void
}

export function TopToolbar({ account, query, onQueryChange, ...actions }: Props) {
  const email = account.email ?? ''
  return (
    <header className="flex h-12 shrink-0 items-center gap-3 border-b bg-background px-3">
      <div className="flex w-[188px] shrink-0 items-center gap-2 max-lg:w-auto">
        <Logo />
        <h1 className="truncate font-semibold max-lg:sr-only">Bulk Mail Messenger</h1>
      </div>

      <div role="search" className="relative w-full max-w-[460px] min-w-24">
        <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-primary" />
        <input
          type="search"
          aria-label="Search mail"
          placeholder="Search by sender, address, subject or text"
          value={query}
          onChange={(event) => onQueryChange(event.target.value)}
          onKeyDown={(event) => event.key === 'Escape' && onQueryChange('')}
          className="h-8 w-full rounded-md border bg-canvas pr-8 pl-9 outline-none placeholder:text-muted-foreground focus:border-ring focus:bg-background focus:ring-1 focus:ring-ring [&::-webkit-search-cancel-button]:hidden"
        />
        {query && (
          <button
            type="button"
            aria-label="Clear search"
            className="absolute inset-y-0 right-0 flex w-8 items-center justify-center text-muted-foreground hover:text-foreground"
            onClick={() => onQueryChange('')}
          >
            <X className="size-4" />
          </button>
        )}
      </div>

      <div className="ml-auto flex shrink-0 items-center gap-1.5">
        <Button size="sm" onClick={actions.onDraft} aria-label="Drafting">
          <PenLine /> <span className="max-md:hidden">Drafting</span>
        </Button>
        <Button size="sm" variant="outline" className="shadow-none" onClick={actions.onSheets} aria-label="Google Sheets">
          <SheetIcon className="text-[#188038]" /> <span className="max-md:hidden">Google Sheets</span>
        </Button>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button size="sm" variant="ghost" aria-label={`Account: ${email}`} className="ml-1 gap-2 px-1.5">
              <span className="relative">
                <Avatar name={account.name ?? ''} email={email} className="size-7" />
                <span className="absolute -right-0.5 -bottom-0.5 size-2.5 rounded-full border-2 border-background bg-[#13a10e]" />
              </span>
              <span className="max-w-44 truncate font-normal max-xl:hidden">{email}</span>
              <ChevronDown className="text-muted-foreground" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-64">
            <DropdownMenuLabel>
              <span className="block truncate">{account.name || email}</span>
              <span className="block truncate text-xs font-normal text-muted-foreground">
                {email} · {account.method === 'oauth' ? 'Microsoft sign-in' : 'app password'}
              </span>
            </DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={actions.onSettings}>
              <Settings /> Settings
            </DropdownMenuItem>
            {account.method === 'oauth' && (
              <DropdownMenuItem onSelect={actions.onReconnect}>
                <RefreshCw /> Reconnect account
              </DropdownMenuItem>
            )}
            <DropdownMenuItem onSelect={actions.onDisconnect}>
              <LogOut /> Disconnect account
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  )
}
