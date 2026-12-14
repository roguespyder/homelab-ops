import { PanelControls } from './Section'
import { createPortal } from 'react-dom'
import { RouteSlot } from '../../components/layout/routeSlot'
import { useState, useContext, type ReactNode } from 'react'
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
  network_device: Network,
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
  description,
  children,
}: {
  title: ReactNode
  description?: string
  children?: ReactNode
}) {
  const target = useContext(RouteSlot)
  return (
    target &&
    createPortal(
      <>
        <div className="route-title">
          <h1>{title}</h1>
          {description && <small>{description}</small>}
        </div>
        {children}
        <PanelControls />
      </>,
      target,
    )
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
export function Time({ value }: { value: string }) {
  return <time dateTime={value}>{timestamp(value)}</time>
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
