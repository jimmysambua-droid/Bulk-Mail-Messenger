import { Placeholder } from '@tiptap/extensions'
import { useEditor } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import { useRef, useState } from 'react'

interface Options {
  subject: string
  html: string
  autofocus?: 'start' | false
  onEdit: (part: 'subject' | 'body') => void
}

/** The subject field and message body, with placeholders inserted wherever the cursor was last. */
export function useEmailEditor({ subject: initialSubject, html, autofocus = false, onEdit }: Options) {
  const [subject, setSubject] = useState(initialSubject)
  const subjectInput = useRef<HTMLInputElement>(null)
  const lastFocused = useRef<'subject' | 'body'>('body')

  const editor = useEditor({
    extensions: [
      StarterKit.configure({ link: { openOnClick: false }, heading: false, codeBlock: false, horizontalRule: false }),
      Placeholder.configure({ placeholder: 'Write your message' }),
    ],
    content: html,
    autofocus,
    editorProps: { attributes: { role: 'textbox', 'aria-label': 'Message body', 'aria-multiline': 'true' } },
    onUpdate: () => onEdit('body'),
    onFocus: () => {
      lastFocused.current = 'body'
    },
  })

  const changeSubject = (next: string) => {
    setSubject(next)
    onEdit('subject')
  }

  const insertPlaceholder = (placeholder: string) => {
    const input = subjectInput.current
    if (lastFocused.current === 'subject' && input) {
      const start = input.selectionStart ?? subject.length
      const end = input.selectionEnd ?? start
      changeSubject(subject.slice(0, start) + placeholder + subject.slice(end))
      requestAnimationFrame(() => {
        input.focus()
        input.setSelectionRange(start + placeholder.length, start + placeholder.length)
      })
    } else {
      editor.chain().focus().insertContent(placeholder).run()
    }
  }

  const subjectProps = {
    ref: subjectInput,
    value: subject,
    placeholder: 'Add a subject',
    onFocus: () => {
      lastFocused.current = 'subject'
    },
    onChange: (event: { target: { value: string } }) => changeSubject(event.target.value),
  }

  return { editor, subject, changeSubject, subjectProps, insertPlaceholder }
}
