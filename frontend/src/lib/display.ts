const names: Record<string, string> = {
  api: 'API',
  gpu: 'GPU capacity',
  cpu: 'CPU capacity',
  'ephemeral-storage': 'Ephemeral storage',
  last_seen: 'Last observed',
  observed_at: 'Observed',
  endpoint_readiness: 'Endpoint readiness',
  requested_bytes: 'Requested capacity',
  capacity_bytes: 'Provisioned capacity',
  ipv4: 'IPv4',
  ipv6: 'IPv6',
  mac_address: 'MAC address',
  fqdn: 'FQDN',
  system_uuid: 'System UUID',
  provider_id: 'Provider ID',
  iot_device: 'IoT device',
  partial: 'Partial success',
}
export function label(key: string) {
  return Object.hasOwn(names, key)
    ? names[key]
    : key.charAt(0).toUpperCase() + key.slice(1).replaceAll('_', ' ')
}
const guid = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i
export function device(a: {
  id: string
  name: string
  display_name?: string
  alias?: string | null
}) {
  if (a.alias) return a.alias
  const name = (a.display_name ?? a.name).trim()
  return name && !guid.test(name)
    ? name
    : 'Unnamed device · ' + a.id.slice(0, 8)
}
export function source(p: {
  provider_name?: string | null
  provider_id: string
}) {
  const name = p.provider_name?.trim() || p.provider_id
  return guid.test(name)
    ? 'Provider · ' + name.slice(0, 8)
    : p.provider_name?.trim() || label(name)
}
export function duration(ms: number) {
  if (!Number.isFinite(ms) || ms < 0) return 'Unavailable'
  if (ms < 1000) return Math.round(ms) + ' ms'
  if (ms < 59950) return (ms / 1000).toFixed(1) + ' s'
  const seconds = Math.round(ms / 1000)
  return Math.floor(seconds / 60) + 'm ' + (seconds % 60) + 's'
}
export function timestamp(value: string | null | undefined, now = new Date()) {
  if (!value) return 'Unavailable'
  const date = new Date(value)
  const delta = date.getTime() - now.getTime()
  if (!Number.isFinite(delta)) return 'Unavailable'
  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  const day =
    date.toDateString() === now.toDateString()
      ? 'Today'
      : date.toDateString() === yesterday.toDateString()
        ? 'Yesterday'
        : date.toLocaleDateString('en-US', { dateStyle: 'medium' })
  return (
    day +
    ' at ' +
    date.toLocaleTimeString('en-US', {
      timeStyle: 'medium',
    })
  )
}

/** Preserve server ranking within groups without relying on ES2024 Map.groupBy. */
export function grouped<T, K>(rows: T[], key: (row: T) => K) {
  const groups = new Map<K, T[]>()
  for (const row of rows) {
    const value = key(row)
    const group = groups.get(value)
    if (group) group.push(row)
    else groups.set(value, [row])
  }
  return groups
}
