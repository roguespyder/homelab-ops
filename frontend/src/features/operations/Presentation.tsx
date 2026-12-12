import { useState, useEffect, type ReactNode } from 'react'
import {
  Boxes,
  Router,
  Network,
  Wifi,
  Server,
  Database,
  Globe,
  HardDrive,
  Camera,
  Printer,
  Shield,
  Monitor,
  Copy,
  Inbox,
  type LucideIcon,
} from 'lucide-react'
import { timestamp } from '../../lib/display'
const icons: Record<string, LucideIcon> = {
  router: Router,
  switch: Network,
  access_point: Wifi,
  physical_host: Server,
  compute_node: Server,
  storage: HardDrive,
  service: Globe,
  database: Database,
  camera: Camera,
  printer: Printer,
  firewall: Shield,
  endpoint: Monitor,
}
export function DeviceIcon({ kind }: { kind: string }) {
  const Icon = icons[kind] ?? Boxes
  return (
    <span className="glyph">
      <Icon size={19} />
    </span>
  )
}
export function Heading({
  title,
  children,
}: {
  title: ReactNode
  children?: ReactNode
}) {
  return (
    <div className="bar">
      <h1 className="mr-auto">{title}</h1>
      {children}
    </div>
  )
}
export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="bar justify-center py-7 text-ops-muted">
      <Inbox />
      {children}
    </div>
  )
}
export function Time({
  value,
  relative = false,
  seconds = false,
}: {
  value: string
  relative?: boolean
  seconds?: boolean
}) {
  const [now, set] = useState(() => new Date())
  useEffect(() => {
    const timer = setInterval(() => set(new Date()), relative ? 10000 : 60000)
    return () => clearInterval(timer)
  }, [relative])
  const display = timestamp(value, now, relative, seconds)
  return (
    <time tabIndex={0} dateTime={value} aria-label={display + ' · ' + value}>
      {display}
      <span className="precision">{value}</span>
    </time>
  )
}
export function Technical({ children }: { children: ReactNode }) {
  return (
    <details>
      <summary>Technical details</summary>
      {children}
    </details>
  )
}
export function IdentifierValue({
  name,
  value,
}: {
  name: string
  value: string
}) {
  const [message, set] = useState('')
  return (
    <div className="bar py-1">
      <span>{name}</span>
      <code>{value}</code>
      <button
        aria-label={'Copy ' + name}
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(value)
            set('Copied')
          } catch {
            set('Copy failed. Select the value manually.')
          }
        }}
      >
        <Copy size={15} />
      </button>
      <span role="status">{message}</span>
    </div>
  )
}
export function ProviderIds({
  item,
}: {
  item: { provider_id: string; provider_instance_id: string }
}) {
  return (
    <>
      <IdentifierValue name="Provider ID" value={item.provider_id} />
      <IdentifierValue name="Instance" value={item.provider_instance_id} />
    </>
  )
}
