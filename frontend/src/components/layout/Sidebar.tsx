import {
  Activity,
  Bell,
  Bot,
  Boxes,
  ChevronLeft,
  ChevronRight,
  Container,
  Globe,
  LayoutDashboard,
  List,
  Network,
  Radar,
  Server,
  Settings,
  Workflow,
  X,
} from 'lucide-react'
import { useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'

interface SidebarProps {
  collapsed: boolean
  mobileOpen: boolean
  onToggle: () => void
  onCloseMobile: () => void
}

// Assistant is usable with recorded evidence even when inference is disabled.
const live = new Set([
  '/',
  '/assets',
  '/discovery',
  '/history',
  '/network',
  '/compute',
  '/workloads',
  '/applications',
  '/topology',
  '/metrics',
  '/alerts',
  '/events',
  '/integrations',
  '/assistant',
])
const navigation = [
  {
    label: 'Operations',
    items: [
      { label: 'Dashboard', path: '/', icon: LayoutDashboard },
      { label: 'Assets', path: '/assets', icon: Boxes },
      { label: 'Discovery', path: '/discovery', icon: Radar },
      { label: 'Run history', path: '/history', icon: List },
      { label: 'Network', path: '/network', icon: Network },
      { label: 'Network Discovery', path: '/network-discovery', icon: Radar },
      { label: 'Compute', path: '/compute', icon: Server },
      { label: 'Workloads', path: '/workloads', icon: Container },
      { label: 'Applications', path: '/applications', icon: Globe },
      { label: 'Topology', path: '/topology', icon: Workflow },
    ],
  },
  {
    label: 'Observability',
    items: [
      { label: 'Metrics', path: '/metrics', icon: Activity },
      { label: 'Alerts', path: '/alerts', icon: Bell },
      { label: 'Events', path: '/events', icon: List },
    ],
  },
  {
    label: 'Intelligence',
    items: [{ label: 'AI Assistant', path: '/assistant', icon: Bot }],
  },
  {
    label: 'Configuration',
    items: [
      { label: 'Integrations', path: '/integrations', icon: Boxes },
      { label: 'Settings', path: '/settings', icon: Settings },
    ],
  },
]

export function Sidebar({
  collapsed,
  mobileOpen,
  onToggle,
  onCloseMobile,
}: SidebarProps) {
  const { pathname, search } = useLocation()
  const [queries, remember] = useState<Record<string, string>>({})
  if (live.has(pathname) && queries[pathname] !== search)
    remember({ ...queries, [pathname]: search })
  return (
    <>
      {mobileOpen && (
        <button
          type="button"
          tabIndex={-1}
          aria-label="Close navigation"
          className="fixed inset-0 z-30 bg-black/60 lg:hidden"
          onClick={onCloseMobile}
        />
      )}

      <aside
        className={[
          'fixed inset-y-0 left-0 z-40 flex flex-col',
          'border-r border-ops-border bg-ops-sidebar',
          'transition-[width,transform] duration-200',
          'lg:sticky lg:top-0 lg:h-screen lg:translate-x-0',
          mobileOpen
            ? 'translate-x-0'
            : 'invisible lg:visible -translate-x-full',
          collapsed ? 'w-64 lg:w-18' : 'w-64',
        ].join(' ')}
      >
        <div className="flex h-18 shrink-0 items-center gap-3 border-b border-ops-border px-4">
          <img src="/favicon.svg" alt="" className="h-9 w-9 shrink-0" />

          <div className={collapsed ? 'lg:hidden' : ''}>
            <div className="whitespace-nowrap text-sm font-bold tracking-wide">
              ROGUESPYDER
              <span className="ml-1 text-ops-accent">OPS</span>
            </div>
            <div className="text-xs text-ops-muted">
              Infrastructure Intelligence
            </div>
          </div>

          <button
            type="button"
            onClick={onCloseMobile}
            id="close-sidebar"
            aria-label="Close sidebar"
            className="ml-auto text-ops-muted lg:hidden"
          >
            <X size={20} />
          </button>
        </div>

        <nav
          aria-label="Main navigation"
          className="flex-1 space-y-4 overflow-y-auto px-3 py-5"
        >
          {navigation.map((group) => (
            <div key={group.label}>
              <div
                className={[
                  'mb-2 px-3 text-[10px] font-semibold',
                  'uppercase tracking-[0.15em] text-ops-muted',
                  collapsed ? 'lg:hidden' : '',
                ].join(' ')}
              >
                {group.label}
              </div>

              <div className="space-y-1">
                {group.items.map(({ label, path, icon: Icon }) => (
                  <NavLink
                    key={path}
                    to={path + (queries[path] ?? '')}
                    end={path === '/'}
                    aria-label={live.has(path) ? label : label + ' Planned'}
                    title={live.has(path) ? label : label + ' · Planned'}
                    onClick={onCloseMobile}
                    className={({ isActive }) =>
                      [
                        'flex items-center gap-3 rounded-lg px-3 py-2',
                        'text-sm transition-colors',
                        isActive
                          ? 'bg-cyan-500/10 text-ops-accent'
                          : 'text-ops-muted hover:bg-ops-hover hover:text-ops-text',
                      ].join(' ')
                    }
                  >
                    <Icon size={19} className="shrink-0" />
                    <span className={collapsed ? 'lg:hidden' : ''}>
                      {label}
                    </span>
                    {!live.has(path) && (
                      <span
                        className={
                          'ml-auto text-[11px] text-slate-400 ' +
                          (collapsed ? 'lg:hidden' : '')
                        }
                      >
                        Planned
                      </span>
                    )}
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>

        <div className="border-t border-ops-border p-3">
          <button
            type="button"
            onClick={onToggle}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-expanded={!collapsed}
            className="hidden w-full items-center gap-3 rounded-lg p-3 text-sm text-ops-muted hover:bg-ops-hover lg:flex"
          >
            {collapsed ? (
              <ChevronRight size={19} />
            ) : (
              <>
                <ChevronLeft size={19} />
                Collapse sidebar
              </>
            )}
          </button>
        </div>
      </aside>
    </>
  )
}
