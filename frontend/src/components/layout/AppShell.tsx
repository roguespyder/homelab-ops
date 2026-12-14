import { RouteSlot } from './routeSlot'
import { useState, useEffect } from 'react'
import { Outlet } from 'react-router-dom'
import { Header } from './Header'
import { Sidebar } from './Sidebar'

const densityKey = 'roguespyder-ops.density'
const SIDEBAR_KEY = 'roguespyder-ops.sidebar.collapsed'

export function AppShell() {
  const [density, setDensity] = useState(() => {
    const saved = localStorage.getItem(densityKey)
    return saved === 'comfortable' || saved === 'expanded' ? saved : 'compact'
  })
  const [collapsed, setCollapsed] = useState(
    () => localStorage.getItem(SIDEBAR_KEY) === 'true',
  )

  const [slot, setSlot] = useState<HTMLDivElement | null>(null)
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
      data-density={density}
      data-collapsed={collapsed}
      onKeyDown={(e) => {
        if (e.key === 'Escape') setMobileOpen(false)
      }}
      className="grid min-h-screen grid-cols-[minmax(0,1fr)] bg-ops-background lg:grid-cols-[auto_minmax(0,1fr)]"
    >
      <Sidebar
        collapsed={collapsed}
        mobileOpen={mobileOpen}
        onToggle={toggleSidebar}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div inert={mobileOpen} className="flex min-w-0 flex-col">
        <Header
          slotRef={setSlot}
          onOpenMobile={() => setMobileOpen(true)}
          density={density}
          change={(value) => {
            localStorage.setItem(densityKey, value)
            setDensity(value)
          }}
        />

        <main className="min-w-0 flex-1 p-3 md:px-5">
          <RouteSlot.Provider value={slot}>
            <Outlet />
          </RouteSlot.Provider>
        </main>

        <footer className="flex flex-wrap justify-between gap-2 border-t border-ops-border px-4 py-4 text-xs text-ops-muted md:px-8">
          <span>RogueSpyder Ops</span>
          <span>Infrastructure Discovery · Observability · Intelligence</span>
        </footer>
      </div>
    </div>
  )
}
