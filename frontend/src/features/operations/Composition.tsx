import { Link } from 'react-router-dom'
import { Topology } from '../../lib/api/contracts'
import { Panel } from './Panels'
import { Time } from './Presentation'

export function Composition() {
  return (
    <Panel
      path="/network/topology?limit=1"
      title="Network composition"
      schema={Topology}
    >
      {(s) => (
        <>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
            {Object.entries({
              Interfaces: s.interfaces,
              Subnets: s.subnets,
              Gateways: s.gateways,
              'IPv4 devices': s.ipv4,
              'IPv6 devices': s.ipv6,
              Ambiguous: s.ambiguous,
            }).map(([name, value]) => (
              <div className="rounded-lg bg-ops-sidebar p-3" key={name}>
                <small>{name}</small>
                <strong className="text-xl">{value}</strong>
              </div>
            ))}
          </div>
          <div className="bar">
            <span className="mr-auto">
              {s.latest ? (
                <>
                  Latest passive evidence <Time relative value={s.latest} />
                </>
              ) : (
                'No passive evidence yet'
              )}
            </span>
            <Link to="/topology">
              Explore topology · {s.relationships} relationships →
            </Link>
          </div>
        </>
      )}
    </Panel>
  )
}
