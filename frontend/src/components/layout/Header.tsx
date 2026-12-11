import { Bot, Menu } from 'lucide-react'
import { Link } from 'react-router-dom'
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
          aria-label="Open navigation"
          onClick={onOpenMobile}
          className="rounded-lg p-2 text-ops-muted hover:bg-ops-hover lg:hidden"
        >
          <Menu size={22} />
        </button>

        <div className="truncate text-sm font-medium text-ops-muted">
          Operations Center
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-4">
        <ApiStatus />

        <Link
          to="/assistant"
          className="flex items-center gap-2 rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-3 py-2 text-sm font-medium text-ops-accent transition-colors hover:bg-cyan-500/20"
        >
          <Bot size={18} />
          Ask AI
        </Link>
      </div>
    </header>
  )
}
