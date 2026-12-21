import { Ellipsis } from 'lucide-react'
import { useLayoutEffect, useRef, useState, useId } from 'react'

type Action = {
  label: string
  disabled?: boolean
  destructive?: boolean
  run: () => void
}

/** A disclosure with native buttons, ordinary Tab order and Escape dismissal. */
export function ServiceMenu({
  name,
  disabled,
  actions,
}: {
  name: string
  disabled: boolean
  actions: Action[]
}) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const id = useId()
  useLayoutEffect(() => {
    if (!open) return
    const menu = panel.current
    const button = trigger.current
    if (!menu || !button) return
    menu.showPopover()
    const position = () => {
      const anchor = button.getBoundingClientRect()
      const width = menu.offsetWidth
      const height = menu.offsetHeight
      menu.style.left =
        Math.max(
          8,
          Math.min(anchor.right - width, window.innerWidth - width - 8),
        ) + 'px'
      menu.style.top =
        Math.max(
          8,
          anchor.bottom + height + 8 <= window.innerHeight
            ? anchor.bottom + 4
            : anchor.top - height - 4,
        ) + 'px'
    }
    position()
    window.addEventListener('resize', position)
    window.addEventListener('scroll', position, true)
    root.current
      ?.querySelector<HTMLButtonElement>(
        '.service-menu-panel button:not(:disabled)',
      )
      ?.focus()
    function outside(event: PointerEvent) {
      if (!root.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', outside)
    return () => {
      document.removeEventListener('pointerdown', outside)
      window.removeEventListener('resize', position)
      window.removeEventListener('scroll', position, true)
      if (menu.matches(':popover-open')) menu.hidePopover()
    }
  }, [open])
  function dismiss() {
    setOpen(false)
    trigger.current?.focus()
  }
  return (
    <div
      ref={root}
      className="service-menu"
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node))
          setOpen(false)
      }}
      onKeyDown={(event) => {
        if (event.key === 'Escape' && open) {
          event.stopPropagation()
          dismiss()
        }
      }}
    >
      <button
        ref={trigger}
        type="button"
        aria-label={`Actions for ${name}`}
        title="Service actions"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        disabled={disabled}
        onClick={() => setOpen(!open)}
      >
        <Ellipsis size={20} aria-hidden="true" />
      </button>
      {open && (
        <div
          ref={panel}
          id={id}
          popover="manual"
          className="service-menu-panel"
          role="group"
          aria-label={`Actions for ${name}`}
        >
          {actions.map((action) => (
            <button
              key={action.label}
              type="button"
              disabled={action.disabled || disabled}
              className={action.destructive ? 'service-destructive' : undefined}
              onClick={() => {
                dismiss()
                action.run()
              }}
            >
              {action.label}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
