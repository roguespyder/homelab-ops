import { useEffect, useState } from 'react'
import { z } from 'zod'
import { Panel, Pager } from './Panels'
import { Time } from './Presentation'

const text = z.string()
const number = z.number().nullish()
const port = z.object({
  name: text,
  kind: text,
  index: number,
  admin: z.boolean().nullable(),
  up: z.boolean().nullable(),
  speed: number,
  duplex: text.nullish(),
  vlans: z.number().array(),
  aggregate: text.nullish(),
  lldp: text.array(),
  gateways: text.array(),
  routes: text.array(),
  rx_errors: number,
  tx_errors: number,
  rx_drops: number,
  tx_drops: number,
})
const device = z.object({
  alias: text,
  role: text,
  adapter: text,
  generation: text,
  state: text,
  observed_at: text.optional(),
  interfaces: z.array(z.object({ port, rx_bps: number, tx_bps: number })),
})
const devices = device.array()
function speed(n: number | null | undefined) {
  if (n == null) return '—'
  return n >= 1e6
    ? (n / 1e6).toLocaleString() + ' Mbit/s'
    : n.toLocaleString() + ' bit/s'
}
function Ports({ row }: { row: z.infer<typeof device> }) {
  const [page, set] = useState(0)
  const index = Math.max(
    0,
    Math.min(page, Math.ceil(row.interfaces.length / 10) - 1),
  )
  return (
    <>
      {row.interfaces
        .slice(index * 10, index * 10 + 10)
        .map(({ port: p, rx_bps, tx_bps }) => (
          <article key={p.name} className="panel p-3">
            <strong>
              {p.name} · {p.kind}
            </strong>{' '}
            · index {p.index ?? '—'}
            <p>
              Admin{' '}
              {p.admin == null ? 'unknown' : p.admin ? 'enabled' : 'disabled'} ·{' '}
              {p.up == null ? 'unknown' : p.up ? 'up' : 'down'} ·{' '}
              {speed(p.speed)} · {p.duplex ?? 'duplex unknown'}
            </p>
            <p>
              Receive {speed(rx_bps)} · Transmit {speed(tx_bps)}
            </p>
            <small>
              RX / TX errors {p.rx_errors ?? '—'} / {p.tx_errors ?? '—'} · drops{' '}
              {p.rx_drops ?? '—'} / {p.tx_drops ?? '—'}
            </small>
            {p.vlans.length > 0 && (
              <p>
                {p.name} → VLAN {p.vlans.join(', ')}
              </p>
            )}
            {p.aggregate && <p>Member of {p.aggregate}</p>}
            {p.lldp.length > 0 && (
              <p>
                LLDP · {p.lldp.length > 1 ? 'ambiguous' : 'observed'} →{' '}
                {p.lldp.join(', ')}
              </p>
            )}
            {p.gateways.length > 0 && <p>Gateways · {p.gateways.join(', ')}</p>}
            {p.routes.length > 0 && <p>Routes · {p.routes.join(', ')}</p>}
          </article>
        ))}
      {row.interfaces.length > 10 && (
        <Pager
          index={index}
          set={set}
          more={(index + 1) * 10 < row.interfaces.length}
        />
      )}
    </>
  )
}
function Device({ row }: { row: z.infer<typeof device> }) {
  const [open, set] = useState(false)
  const vlans = new Set(row.interfaces.flatMap((x) => x.port.vlans))
  const [now, tick] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => tick(Date.now()), 30000)
    return () => clearInterval(timer)
  }, [])
  const stale = row.observed_at && Date.parse(row.observed_at) < now - 300000
  return (
    <details
      className="panel p-3 [overflow-wrap:anywhere]"
      onToggle={(e) => set(e.currentTarget.open)}
    >
      <summary>
        {row.alias} · {row.role} · {stale ? 'stale' : row.state} ·{' '}
        {row.interfaces.filter((x) => x.port.up).length} up of{' '}
        {row.interfaces.length} · {vlans.size} VLANs
      </summary>
      <p>
        {row.adapter} · generation {row.generation} ·{' '}
        {row.observed_at ? (
          <Time value={row.observed_at} />
        ) : (
          'No current sample'
        )}
      </p>
      {open && <Ports row={row} />}
    </details>
  )
}
export function Infrastructure() {
  const [filter, set] = useState('')
  return (
    <Panel
      title="Managed infrastructure"
      path="/network/management"
      schema={devices}
    >
      {(rows) =>
        rows.length ? (
          <div className="space-y-2">
            <p>Observed interface evidence · physical cabling unverified</p>
            <label>
              Filter infrastructure{' '}
              <input
                type="search"
                value={filter}
                onChange={(e) => set(e.target.value)}
                placeholder="Alias, role or adapter"
              />
            </label>
            {rows
              .filter((r) =>
                [r.alias, r.role, r.adapter]
                  .join(' ')
                  .toLowerCase()
                  .includes(filter.toLowerCase()),
              )
              .map((r) => (
                <Device key={r.alias + '/' + r.generation} row={r} />
              ))}
          </div>
        ) : (
          <p>No management integrations configured.</p>
        )
      }
    </Panel>
  )
}
