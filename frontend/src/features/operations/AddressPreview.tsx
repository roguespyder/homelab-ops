/** Compare complete address tokens so a visible .10 never hides a distinct .1. */
function contains(value: string | null | undefined, ip: string) {
  return value
    ?.toLowerCase()
    .split(/[^a-f0-9.:]+/)
    .includes(ip.toLowerCase())
}

/** The API puts the preferred address of each family first, before truncating. */
export function AddressPreview({
  addresses = [],
  count = addresses.length,
  name,
  secondary,
}: {
  addresses?: string[]
  count?: number
  name?: string | null
  secondary?: string | null
}) {
  const first = [
    addresses.find((v) => !v.includes(':')),
    addresses.find((v) => v.includes(':')),
  ].filter((ip): ip is string => !!ip)
  const extra = count - first.length
  const visible = first.filter(
    (ip) => !contains(name, ip) && !contains(secondary, ip),
  )
  if (!visible.length && extra <= 0) return null
  return (
    <div className="address-preview">
      {visible.map((ip) => (
        <small key={ip}>{ip}</small>
      ))}
      {extra > 0 && <small>+{extra} more</small>}
    </div>
  )
}
