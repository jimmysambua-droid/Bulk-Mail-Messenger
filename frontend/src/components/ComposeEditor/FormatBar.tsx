import type { Editor } from '@tiptap/react'
import { useEditorState } from '@tiptap/react'
import {
  Bold,
  Braces,
  ChevronDown,
  Italic,
  Link as LinkIcon,
  List,
  ListOrdered,
  type LucideIcon,
  Redo2,
  Strikethrough,
  Underline,
  Undo2,
} from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { IconButton } from '@/components/common'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { cn } from '@/utils/cn'

export const defaultPlaceholders = ['First Name', 'Name', 'Email', 'Phone', 'LinkedIn', 'Stack', 'Location']

interface Props {
  editor: Editor
  onInsert: (placeholder: string) => void
  placeholders?: string[]
}

export function FormatBar({ editor, onInsert, placeholders = defaultPlaceholders }: Props) {
  const state = useEditorState({
    editor,
    selector: ({ editor }) => ({
      bold: editor.isActive('bold'),
      italic: editor.isActive('italic'),
      underline: editor.isActive('underline'),
      strike: editor.isActive('strike'),
      bulletList: editor.isActive('bulletList'),
      orderedList: editor.isActive('orderedList'),
      link: editor.isActive('link'),
      canUndo: editor.can().undo(),
      canRedo: editor.can().redo(),
    }),
  })

  const toggle = (label: string, icon: LucideIcon, active: boolean, run: () => void) => (
    <IconButton
      key={label}
      label={label}
      icon={icon}
      aria-pressed={active}
      className={cn(active && 'bg-selected text-primary hover:bg-selected')}
      onMouseDown={(event) => event.preventDefault()}
      onClick={run}
    />
  )
  const divider = <span className="mx-1 h-5 w-px bg-border" aria-hidden />

  return (
    <div role="toolbar" aria-label="Formatting" className="flex flex-wrap items-center gap-0.5 border-b px-4 py-1">
      {toggle('Bold', Bold, state.bold, () => editor.chain().focus().toggleBold().run())}
      {toggle('Italic', Italic, state.italic, () => editor.chain().focus().toggleItalic().run())}
      {toggle('Underline', Underline, state.underline, () => editor.chain().focus().toggleUnderline().run())}
      {toggle('Strikethrough', Strikethrough, state.strike, () => editor.chain().focus().toggleStrike().run())}
      {divider}
      {toggle('Bulleted list', List, state.bulletList, () => editor.chain().focus().toggleBulletList().run())}
      {toggle('Numbered list', ListOrdered, state.orderedList, () => editor.chain().focus().toggleOrderedList().run())}
      <LinkButton editor={editor} active={state.link} />
      {divider}
      <IconButton label="Undo" icon={Undo2} disabled={!state.canUndo} onClick={() => editor.chain().focus().undo().run()} />
      <IconButton label="Redo" icon={Redo2} disabled={!state.canRedo} onClick={() => editor.chain().focus().redo().run()} />
      {divider}
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="sm">
            <Braces className="text-primary" /> Insert placeholder <ChevronDown className="text-muted-foreground" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="max-h-80" onCloseAutoFocus={(event) => event.preventDefault()}>
          {placeholders.map((name) => (
            <DropdownMenuItem key={name} onSelect={() => onInsert(name === 'First Name' ? '{{First Name|there}}' : `{{${name}}}`)}>
              {`{{${name}}}`}
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  )
}

function LinkButton({ editor, active }: { editor: Editor; active: boolean }) {
  const [open, setOpen] = useState(false)
  const [url, setUrl] = useState('')

  const apply = (event: FormEvent) => {
    event.preventDefault()
    const trimmed = url.trim()
    const href = /^(https?:|mailto:)/i.test(trimmed) ? trimmed : `https://${trimmed}`
    const chain = editor.chain().focus().extendMarkRange('link')
    if (!trimmed) chain.unsetLink().run()
    else if (editor.state.selection.empty && !active) {
      chain.insertContent({ type: 'text', text: trimmed, marks: [{ type: 'link', attrs: { href } }] }).run()
    } else chain.setLink({ href }).run()
    setOpen(false)
  }

  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        if (next) setUrl(editor.getAttributes('link').href ?? '')
        setOpen(next)
      }}
    >
      <PopoverTrigger asChild>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="Link"
          title="Link"
          aria-pressed={active}
          className={cn(active && 'bg-selected text-primary hover:bg-selected')}
        >
          <LinkIcon />
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-80 p-3">
        <form onSubmit={apply} className="flex gap-2">
          <Input aria-label="Link address" placeholder="https://" value={url} onChange={(event) => setUrl(event.target.value)} autoFocus />
          <Button type="submit" size="sm" className="h-9">
            {url.trim() || !active ? 'Apply' : 'Remove'}
          </Button>
        </form>
      </PopoverContent>
    </Popover>
  )
}
