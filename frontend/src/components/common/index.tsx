import type { LucideIcon } from 'lucide-react'
import { LoaderCircle } from 'lucide-react'
import type { ComponentProps, ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { cn } from '@/utils/cn'
import { initials } from '@/utils/format'

export function Logo({ className }: { className?: string }) {
  return <img src="/icon.svg" alt="" className={cn('size-6', className)} />
}

export function Spinner({ label, className }: { label?: string; className?: string }) {
  return (
    <span role="status" className={cn('inline-flex items-center gap-2 text-muted-foreground', className)}>
      <LoaderCircle className="size-4 animate-spin" aria-hidden />
      {label ? <span>{label}…</span> : <span className="sr-only">Loading</span>}
    </span>
  )
}

const avatarColors = ['bg-[#8764b8]', 'bg-[#038387]', 'bg-[#0f6cbd]', 'bg-[#ca5010]', 'bg-[#69797e]', 'bg-[#b4447a]']

export function Avatar({ name, email, className }: { name: string; email: string; className?: string }) {
  const seed = [...(email || name)].reduce((sum, char) => sum + char.charCodeAt(0), 0)
  return (
    <span
      aria-hidden
      className={cn(
        'flex size-8 shrink-0 items-center justify-center rounded-full text-xs font-semibold text-white select-none',
        avatarColors[seed % avatarColors.length],
        className,
      )}
    >
      {initials(name, email)}
    </span>
  )
}

export function Empty({ icon: Icon, title, children }: { icon: LucideIcon; title: string; children?: ReactNode }) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-2 p-8 text-center">
      <Icon className="mb-1 size-10 text-primary/40" strokeWidth={1.25} aria-hidden />
      <p className="font-semibold">{title}</p>
      {children && <div className="max-w-72 text-muted-foreground">{children}</div>}
    </div>
  )
}

export function Notice({ tone = 'info', children }: { tone?: 'info' | 'warning' | 'error'; children: ReactNode }) {
  return (
    <div
      role={tone === 'error' ? 'alert' : undefined}
      className={cn(
        'rounded-md border px-3 py-2',
        tone === 'info' && 'border-[#cfe4fa] bg-accent',
        tone === 'warning' && 'border-[#f4dfb0] bg-[#fff9ec] text-[#5c3d00]',
        tone === 'error' && 'border-[#f1c9d0] bg-[#fdf3f4] text-[#8e1f33]',
      )}
    >
      {children}
    </div>
  )
}

/** An icon-only button with its name in a tooltip. */
export function IconButton({
  label,
  icon: Icon,
  ...props
}: { label: string; icon: LucideIcon } & ComponentProps<typeof Button>) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button variant="ghost" size="icon-sm" aria-label={label} {...props}>
          <Icon />
        </Button>
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  )
}

export function Field({
  label,
  htmlFor,
  hint,
  children,
  className,
}: {
  label: string
  htmlFor: string
  hint?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <div className={cn('grid content-start gap-1', className)}>
      <label htmlFor={htmlFor} className="font-medium">
        {label}
      </label>
      {children}
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  )
}
