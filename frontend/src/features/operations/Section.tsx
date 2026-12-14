import {
  ChevronDown,
  ChevronRight,
  ChevronsDownUp,
  ChevronsUpDown,
} from 'lucide-react'
import { useEffect, useId, useState, type ReactNode } from 'react'
import { useLocation } from 'react-router-dom'

const eventName = 'ops:panels'

/** Only mounted panels participate. Never open individual records or raw evidence in bulk. */
export function PanelControls() {
  return (
    <div className="panel-actions" role="group" aria-label="Page panels">
      {[true, false].map((open) => {
        const label = (open ? 'Expand' : 'Collapse') + ' all panels'
        return (
          <button
            key={label}
            type="button"
            aria-label={label}
            title={label}
            onClick={() =>
              window.dispatchEvent(new CustomEvent(eventName, { detail: open }))
            }
          >
            {open ? <ChevronsUpDown size={16} /> : <ChevronsDownUp size={16} />}
          </button>
        )
      })}
    </div>
  )
}

/** Keep controls outside the toggle and content mounted so filters, focus
 * targets and query lifetimes survive a collapse. Keys contain no resource data. */
export function Section({
  title,
  preference,
  summary,
  actions,
  children,
  initial = true,
}: {
  title: string
  preference?: string
  summary?: ReactNode
  actions?: ReactNode
  children: ReactNode
  initial?: boolean
}) {
  const route = useLocation().pathname.split('/')[1] || 'overview'
  const key = 'ops.panel.' + route + '.' + (preference ?? title)
  const id = useId()
  const [open, set] = useState(() => {
    try {
      return (localStorage.getItem(key) ?? String(initial)) === 'true'
    } catch {
      return initial
    }
  })
  useEffect(() => {
    function change(event: Event) {
      set((event as CustomEvent<boolean>).detail)
    }
    const panel = document.getElementById(id)
    function reveal() {
      set(true)
    }
    panel?.addEventListener('ops:reveal', reveal)
    window.addEventListener(eventName, change)
    return () => {
      window.removeEventListener(eventName, change)
      panel?.removeEventListener('ops:reveal', reveal)
    }
  }, [id])
  useEffect(() => {
    try {
      localStorage.setItem(key, String(open))
    } catch {
      /* Session-only when storage is blocked. */
    }
  }, [open, key])
  return (
    <section className="ops-section" data-open={open}>
      <div className="bar section-heading">
        <button
          aria-expanded={open}
          aria-controls={id}
          aria-label={(open ? 'Collapse ' : 'Expand ') + title}
          type="button"
          onClick={() => set(!open)}
        >
          {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
        </button>
        <h2>{title}</h2>
        <div className="section-summary">{summary}</div>
        {actions}
      </div>
      <div className="section-body" id={id} hidden={!open}>
        {children}
      </div>
    </section>
  )
}
