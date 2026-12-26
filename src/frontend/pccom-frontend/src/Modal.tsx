import { useLayoutEffect, useRef } from 'react'
import type { ReactNode } from 'react'

/** Native modal makes the page behind it inert. Keep the original trigger for Escape and cancellation. */
export default function Modal({
  titleId,
  busy,
  close,
  children,
}: {
  titleId: string
  busy: boolean
  close: () => void
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useLayoutEffect(() => {
    const el = ref.current!
    const previous = document.activeElement
    el.showModal()
    el.querySelector<HTMLInputElement>('input')?.focus({ preventScroll: true })
    el.scrollTop = 0
    return () => {
      el.close()
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus()
    }
  }, [])

  return (
    <dialog
      className="modal panel"
      aria-labelledby={titleId}
      aria-modal="true"
      ref={ref}
      onCancel={(e) => {
        e.preventDefault()
        if (!busy) close()
      }}
      onKeyDown={(e) => {
        if (e.key !== 'Tab') return
        const fields = Array.from(
          e.currentTarget.querySelectorAll<HTMLElement>(
            'button:enabled, input:enabled, select:enabled, textarea:enabled, a[href]',
          ),
        )
        const first = fields[0],
          last = fields.at(-1)
        if (!first || !last) {
          e.preventDefault()
          return
        }
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault()
          last.focus()
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault()
          first.focus()
        }
      }}
    >
      {children}
    </dialog>
  )
}
