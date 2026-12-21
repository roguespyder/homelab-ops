import { useEffect, useRef, useState } from 'react'
import {
  Bot,
  Box,
  ChartNoAxesCombined,
  Cloud,
  Code2,
  Cpu,
  Flame,
  GitFork,
  HardDrive,
  Network,
  Server,
  Shield,
  ShipWheel,
  Wifi,
  Workflow,
} from 'lucide-react'

// Local Lucide symbols (ISC and MIT licenses), including application-inspired choices.
const serviceIcons = {
  server: Server,
  shield: Shield,
  wifi: Wifi,
  cloud: Cloud,
  cpu: Cpu,
  box: Box,
  firewall: Shield,
  router: Network,
  storage: HardDrive,
  github: GitFork,
  proxmox: Cpu,
  n8n: Workflow,
  ollama: Bot,
  rancher: ShipWheel,
  grafana: ChartNoAxesCombined,
  prometheus: Flame,
  roguespyder: Code2,
}

const aliases: Record<string, keyof typeof serviceIcons> = {
  pfsense: 'firewall',
  mikrotik: 'router',
  nas: 'storage',
  github: 'github',
  proxmox: 'proxmox',
  n8n: 'n8n',
  ollama: 'ollama',
  rancher: 'rancher',
  grafana: 'grafana',
  prometheus: 'prometheus',
  'roguespyder ops': 'roguespyder',
}

function RasterIcon({ value }: { value: string }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let active = true
    async function draw() {
      try {
        const bytes = Uint8Array.from(atob(value.slice(4)), (char) =>
          char.charCodeAt(0),
        )
        if (
          bytes[0] !== 137 ||
          bytes[1] !== 80 ||
          bytes[2] !== 78 ||
          bytes[3] !== 71
        )
          throw new Error('Invalid PNG signature')
        const bitmap = await createImageBitmap(
          new Blob([bytes], { type: 'image/png' }),
        )
        try {
          if (bitmap.width > 48 || bitmap.height > 48)
            throw new Error('Invalid icon dimensions')
          if (active)
            canvas.current?.getContext('2d')?.drawImage(bitmap, 0, 0, 48, 48)
        } finally {
          bitmap.close()
        }
      } catch {
        if (active) setFailed(true)
      }
    }
    void draw()
    return () => {
      active = false
    }
  }, [value])
  return failed ? (
    <Server size={22} aria-hidden="true" />
  ) : (
    <canvas
      ref={canvas}
      width={48}
      height={48}
      className="service-raster"
      aria-hidden="true"
    />
  )
}

export function ServiceIcon({ icon, name }: { icon: string; name: string }) {
  if (/^png:[A-Za-z0-9+/]+={0,2}$/.test(icon) && icon.length <= 4096) {
    return <RasterIcon key={icon} value={icon} />
  }
  if (/^custom:[A-Za-z0-9]{1,4}$/.test(icon)) {
    return (
      <span className="service-monogram" aria-hidden="true">
        {icon.slice(7).toUpperCase()}
      </span>
    )
  }
  const automatic = Object.entries(aliases).find(
    ([prefix]) =>
      name.toLowerCase() === prefix ||
      name.toLowerCase().startsWith(prefix + ' ') ||
      name.toLowerCase().startsWith(prefix + '-'),
  )?.[1]
  const key = icon === 'auto' ? automatic : icon
  const Icon =
    key && Object.hasOwn(serviceIcons, key)
      ? serviceIcons[key as keyof typeof serviceIcons]
      : Server
  return <Icon size={22} aria-hidden="true" />
}

export function ServiceIconOptions() {
  return (
    <>
      {Object.keys(serviceIcons).map((value) => (
        <option key={value} value={value}>
          {value.charAt(0).toUpperCase() + value.slice(1)}
        </option>
      ))}
    </>
  )
}
