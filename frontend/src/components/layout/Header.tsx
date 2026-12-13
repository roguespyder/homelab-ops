import { useLayoutEffect, useRef } from 'react'
import { applyTheme, themes } from './theme'
import { Menu } from 'lucide-react'

import { ApiStatus } from '../ui/ApiStatus'

interface HeaderProps {
  slotRef: (node: HTMLDivElement | null) => void
  density: string
  change: (value: string) => void
  onOpenMobile: () => void
}

export function Header({
  slotRef,
  onOpenMobile,
  density,
  change,
}: HeaderProps) {
  const header = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    const element = header.current!
    const observer = new ResizeObserver(() => {
      document.documentElement.style.setProperty(
        '--header-height',
        element.offsetHeight + 'px',
      )
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  return (
    <header
      ref={header}
      className="app-header sticky top-0 z-20 border-b border-ops-border bg-ops-background"
    >
      <div className="header-brand flex min-w-0 items-center gap-3">
        <button
          type="button"
          id="open-sidebar"
          aria-label="Open navigation"
          onClick={onOpenMobile}
          className="rounded-lg p-2 text-ops-muted hover:bg-ops-hover lg:hidden"
        >
          <Menu size={22} />
        </button>

        <div className="hidden sm:block truncate text-sm font-medium text-ops-muted">
          RogueSpyder Ops
        </div>
      </div>

      <div className="route-slot ops" ref={slotRef} />
      <div className="display-controls">
        <select
          aria-label="Theme"
          defaultValue={document.documentElement.dataset.theme}
          onChange={(e) => applyTheme(e.target.value)}
        >
          {themes.map((theme) => (
            <option key={theme}>{theme}</option>
          ))}
        </select>
        <select
          aria-label="Display density"
          value={density}
          onChange={(e) => change(e.target.value)}
          className="rounded-md border border-slate-600 bg-ops-surface p-2 text-xs"
        >
          <option value="compact">Compact</option>
          <option value="comfortable">Comfortable</option>
          <option value="expanded">Expanded</option>
        </select>
        <ApiStatus />
      </div>
    </header>
  )
}
