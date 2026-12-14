import type { z } from 'zod'
import { Link } from 'react-router-dom'
import type {
  AddressClaim,
  Asset,
  Identifier,
  NetworkInterface,
} from '../../lib/api/contracts'
import { grouped, label } from '../../lib/display'
import { IdentifierValue, Technical, Time } from './Presentation'
import { Section } from './Section'
import { Table } from './Panels'

type Port = z.infer<typeof NetworkInterface>
type RecordAsset = z.infer<typeof Asset>

function Family({ port, version }: { port: Port; version: 4 | 6 }) {
  const [primary, ...more] = port.addresses.filter(
    (ip) => ip.includes(':') === (version === 6),
  )
  if (!primary) return '—'
  return (
    <div>
      {primary}
      {port.defaults.includes(version) && <small>Default route</small>}
      {!!more.length && (
        <details>
          <summary>
            +{more.length} more IPv{version}
          </summary>
          {more.map((ip) => (
            <IdentifierValue
              key={ip}
              name={port.name + ' IPv' + version}
              value={ip}
            />
          ))}
        </details>
      )}
    </div>
  )
}

function Ports({ ports }: { ports: Port[] }) {
  return (
    <Table columns={['Interface', 'Category', 'IPv4', 'IPv6', 'MAC', 'State']}>
      {ports.map((port) => (
        <tr key={port.observation}>
          <td data-column="Interface">
            <div>
              <strong>{port.name}</strong>
              <Technical>
                {port.kind} · {port.scope} · <Time value={port.observed_at} />
                {port.run && (
                  <Link className="block" to={'/history/' + port.run}>
                    Discovery run
                  </Link>
                )}
                <IdentifierValue name="Observation" value={port.observation} />
                {port.route_observations?.map((id, i) => (
                  <IdentifierValue
                    key={id}
                    name={'IPv' + port.defaults[i] + ' route observation'}
                    value={id}
                  />
                ))}
                <IdentifierValue name="Interface" value={port.name} />
                {port.mac && <IdentifierValue name="MAC" value={port.mac} />}
                {port.addresses.map((ip) => (
                  <IdentifierValue
                    key={ip}
                    name={ip.includes(':') ? 'IPv6' : 'IPv4'}
                    value={ip}
                  />
                ))}
              </Technical>
            </div>
          </td>
          <td data-column="Category">{port.category}</td>
          <td data-column="IPv4">
            <Family port={port} version={4} />
          </td>
          <td data-column="IPv6">
            <Family port={port} version={6} />
          </td>
          <td data-column="MAC">{port.mac || '—'}</td>
          <td data-column="State">{port.state || 'Unknown'}</td>
        </tr>
      ))}
    </Table>
  )
}

export function Unassociated({ rows }: { rows: z.infer<typeof Identifier>[] }) {
  return (
    <div className="independent-identifiers">
      {rows.map((item, index) => (
        <div key={index}>
          <small>
            {item.scope?.startsWith('Kubernetes')
              ? item.scope.split(' · ').slice(0, 2).join(' · ')
              : label(item.identifier_type)}
          </small>
          <span>{item.value}</span>
        </div>
      ))}
    </div>
  )
}

export function Interfaces({ ports }: { ports: Port[] }) {
  const groups = grouped(ports, (p) => p.category)
  const primary = ports.filter((p) =>
    ['Physical', 'Wireless', 'Bonds and VLANs', 'Other'].includes(p.category),
  )
  return (
    <Section title="Network interfaces" summary={ports.length + ' interfaces'}>
      {!!primary.length && <Ports ports={primary} />}
      {[...groups].map(([category, rows]) =>
        primary.includes(rows[0]) ? null : (
          <details key={category}>
            <summary>
              {category} · {rows.length}
            </summary>
            <Ports ports={rows} />
          </details>
        ),
      )}
    </Section>
  )
}

export function Claims({ claims }: { claims: z.infer<typeof AddressClaim>[] }) {
  if (!claims.length) return null
  return (
    <div>
      <small>
        Kubernetes reports · matching addresses alone cannot establish ownership
        across networks.
      </small>
      {claims.map((c) => (
        <div className="bar" key={[c.observation, c.role, c.address].join('/')}>
          {c.historical && <strong>Historical</strong>}
          {c.address} · {c.role} · {c.instance} · <Time value={c.observed_at} />
          {c.asset_id && <Link to={'/assets/' + c.asset_id}>Reported by</Link>}
          <Technical>
            <IdentifierValue name="Observation" value={c.observation} />
          </Technical>
        </div>
      ))}
    </div>
  )
}

export function Associations({ asset }: { asset: RecordAsset }) {
  return (
    <>
      {asset.held_alias && (
        <p>Alias withheld while identity is ambiguous · {asset.held_alias}</p>
      )}
      {asset.alias_conflict && (
        <p role="alert">
          Conflicting aliases. Each name stays with its original asset or link.
        </p>
      )}
      {asset.associations?.map((a) => (
        <div className="panel" key={a.key}>
          <div className="bar">
            <Link to={'/network?device_key=' + a.key}>
              {a.scope} · Network evidence
            </Link>
            {a.alias && <span>Saved link alias · {a.alias}</span>}
            {a.confirmed_address && (
              <strong>
                {a.binding_source || 'Scoped MAC'} · confirmed by MAC and node
                InternalIP
              </strong>
            )}
            {a.possible.map((id, i) => (
              <Link key={id} to={'/assets/' + id}>
                Possible node match {i + 1} · address overlap only
              </Link>
            ))}
          </div>
          {!!a.claims.length && (
            <details>
              <summary>
                Kubernetes address reports ·{' '}
                {[
                  ...new Set(
                    a.claims.map(
                      (c) => (c.historical ? 'Historical ' : '') + c.role,
                    ),
                  ),
                ].join(', ')}
              </summary>
              <Claims claims={a.claims} />
            </details>
          )}
        </div>
      ))}
    </>
  )
}
