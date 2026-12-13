import { Menu } from 'lucide-react'

import { ApiStatus } from '../ui/ApiStatus'

interface HeaderProps {
  density: string
  change: (value: string) => void
  onOpenMobile: () => void
}

export function Header({ onOpenMobile, density, change }: HeaderProps) {
  return (
    <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-4 border-b border-ops-border bg-ops-background/95 px-4 backdrop-blur md:px-8">
      <div className="flex min-w-0 items-center gap-3">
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

      <div className="flex min-w-0 items-center gap-2 sm:gap-4">
        <select aria-label="Display density" value={density} onChange={e => change(e.target.value)}
          className="rounded-md border border-slate-600 bg-ops-surface p-2 text-xs">
          <option value="compact">Compact</option>
          <option value="comfortable">Comfortable</option>
          <option value="expanded">Expanded</option>
        </select>
        <ApiStatus />
      </div>
    </header>
  )
}
