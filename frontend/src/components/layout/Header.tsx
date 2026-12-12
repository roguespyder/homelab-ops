import { Menu } from 'lucide-react'

import { ApiStatus } from '../ui/ApiStatus'

interface HeaderProps {
  onOpenMobile: () => void
}

export function Header({ onOpenMobile }: HeaderProps) {
  return (
    <header className="sticky top-0 z-20 flex h-18 items-center justify-between gap-4 border-b border-ops-border bg-ops-background/95 px-4 backdrop-blur md:px-8">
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

      <div className="flex shrink-0 items-center gap-4">
        <ApiStatus />
      </div>
    </header>
  )
}
