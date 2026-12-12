import { useState, useEffect } from 'react'
import { Outlet } from 'react-router-dom'
import { Header } from './Header'
import { Sidebar } from './Sidebar'

const SIDEBAR_KEY = 'roguespyder-ops.sidebar.collapsed'

export function AppShell() {
  const [collapsed, setCollapsed] = useState(
    () => localStorage.getItem(SIDEBAR_KEY) === 'true',
  )

  const [mobileOpen, setMobileOpen] = useState(false)

  useEffect(() => {
    if (!mobileOpen) return
    const desktop = matchMedia('(min-width: 64rem)')
    const close = () => setMobileOpen(false)
    desktop.addEventListener('change', close)
    document.getElementById('close-sidebar')?.focus()
    return () => {
      desktop.removeEventListener('change', close)
      document.getElementById('open-sidebar')?.focus()
    }
  }, [mobileOpen])

  function toggleSidebar() {
    const next = !collapsed
    setCollapsed(next)
    localStorage.setItem(SIDEBAR_KEY, String(next))
  }

  return (
    <div
      onKeyDown={(e) => {
        if (e.key === 'Escape') setMobileOpen(false)
      }}
      className="flex min-h-screen bg-ops-background"
    >
      <Sidebar
        collapsed={collapsed}
        mobileOpen={mobileOpen}
        onToggle={toggleSidebar}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div inert={mobileOpen} className="flex min-w-0 flex-1 flex-col">
        <Header onOpenMobile={() => setMobileOpen(true)} />

        <main className="flex-1 p-4 md:p-8">
          <Outlet />
        </main>

        <footer className="flex flex-wrap justify-between gap-2 border-t border-ops-border px-4 py-4 text-xs text-ops-muted md:px-8">
          <span>RogueSpyder Ops</span>
          <span>Infrastructure Discovery · Observability · Intelligence</span>
        </footer>
      </div>
    </div>
  )
}
