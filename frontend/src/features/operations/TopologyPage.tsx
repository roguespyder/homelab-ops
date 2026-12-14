import { AddressPreview } from './AddressPreview'
import { Infrastructure } from './Infrastructure'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import type { z } from 'zod'
import {
  Topology,
  Relation,
  NetworkPageData,
  relationshipKinds,
} from '../../lib/api/contracts'
import { Badge, Pager, Panel, Table } from './Panels'
import { Empty, Technical, Time } from './Presentation'
import { Refresh } from './Refresh'
import { LogicalGraph } from './LogicalGraph'
import { Evidence } from './NetworkPage'
import { visible } from './visible'

type Edge = z.infer<typeof Relation>
function inspectKey(e: Edge) {
  return JSON.stringify([
    e.scope,
    e.kind,
    e.target,
    e.via,
    e.table,
    e.device,
    e.evidence[0].instance,
    e.evidence[0].route_type,
  ])
}

function Inspection({ edge }: { edge: Edge }) {
  return (
    <div className="panel">
      <h2>Relationship evidence</h2>
      <p>
        {visible(edge.scope)} · {edge.kind} · {visible(edge.target)}{' '}
        {edge.via && 'via ' + visible(edge.via)}{' '}
        {edge.table && ' · table ' + visible(edge.table)}{' '}
        <Badge value={edge.certainty} />
      </p>
      {edge.evidence.map((source, i) => (
        <article key={i}>
          <strong>
            {visible(source.provider)} · {visible(source.instance)}
          </strong>{' '}
          · <Time value={source.observed_at} /> · Confidence{' '}
          {source.confidence ?? 'unspecified'}
          {source.route_type && ' · ' + visible(source.route_type)}{' '}
          {source.metric != null && ' · metric ' + source.metric}
          <Technical>
            <code>Observation {source.observation}</code>
            <br />
            Run{' '}
            {source.run ? (
              <Link to={'/history/' + source.run}>{source.run}</Link>
            ) : (
              'Unavailable'
            )}
          </Technical>
        </article>
      ))}
      {edge.device && (
        <Panel
          title="Device identity"
          path={'/network/devices/' + edge.device}
          schema={NetworkPageData.shape.items.element}
        >
          {(device) => (
            <>
              <div className="bar">
                <Badge value={device.identity} />
                <strong>
                  {device.display_name ||
                    device.names.map(visible).join(' · ') ||
                    device.addresses[0] ||
                    device.hardware}
                </strong>
                {device.hardware} · {visible(device.vendor ?? 'Unknown vendor')}
                {(device.inventory_id || device.asset_id) && (
                  <Link
                    to={'/assets/' + (device.inventory_id || device.asset_id)}
                  >
                    View asset
                  </Link>
                )}
              </div>
              <AddressPreview
                addresses={device.addresses}
                count={device.address_count}
                name={
                  device.display_name || device.names[0] || device.addresses[0]
                }
                secondary={edge.target}
              />
              <Evidence
                key={device.id}
                device={device.id}
                hasNames={device.name_count > 0}
              />
            </>
          )}
        </Panel>
      )}
    </div>
  )
}
const limit = 8
export function TopologyPage() {
  const [index, page] = useState(0)
  const [filters, apply] = useSearchParams()
  const [selection, set] = useState('')
  const [table, setTable] = useState(
    () => localStorage.getItem('ops.topology') === 'table',
  )
  function toggle(next: boolean) {
    setTable(next)
    localStorage.setItem('ops.topology', next ? 'table' : 'graph')
  }
  const change = (i: number) => {
    page(i)
    set('')
  }
  const params = new URLSearchParams(filters)
  params.set('limit', String(limit))
  params.set('offset', String(index * limit))
  return (
    <Refresh
      title="Topology"
      description="Historical logical relationships. Physical links, complete paths and current reachability are unknown."
    >
      <form
        key={filters.toString()}
        className="bar"
        onSubmit={(e) => {
          e.preventDefault()
          const query = new URLSearchParams()
          new FormData(e.currentTarget).forEach((value, key) => {
            if (value) query.set(key, String(value))
          })
          apply(query.toString())
          change(0)
        }}
        onReset={() => {
          apply('')
          change(0)
        }}
      >
        <input
          type="search"
          maxLength={128}
          aria-label="Search topology"
          name="search"
          defaultValue={filters.get('search') ?? ''}
          className="w-80"
          placeholder="Address, scope, name or vendor"
        />
        <select
          defaultValue={filters.get('kind') ?? ''}
          name="kind"
          aria-label="Relationship type"
        >
          <option value="">All relationships</option>
          {relationshipKinds.map((k) => (
            <option key={k} value={k}>
              {k}
            </option>
          ))}
        </select>
        <select
          aria-label="Device identity"
          name="identity"
          defaultValue={filters.get('identity') || ''}
        >
          <option value="">All device identities</option>
          <option value="verified">Verified identity</option>
          <option value="provisional">Provisional identity</option>
          <option value="ambiguous">Ambiguous identity</option>
        </select>
        <button className="primary">Apply filters</button>
        <button type="reset">Reset</button>
      </form>
      <Panel
        title="Logical relationships"
        path={'/network/topology?' + params}
        schema={Topology}
      >
        {(s) => {
          const selected = s.items.find((e) => inspectKey(e) === selection)
          const select = (e: Edge) => set(inspectKey(e))
          return (
            <>
              <div className="bar">
                <span className="mr-auto">
                  {s.total} matching · {s.interfaces} interfaces · {s.subnets}{' '}
                  subnets · {s.gateways} gateways · {s.devices} devices
                </span>
                <button aria-pressed={!table} onClick={() => toggle(false)}>
                  Graph
                </button>
                <button aria-pressed={table} onClick={() => toggle(true)}>
                  Table
                </button>
              </div>
              {s.groups && s.groups.length > 0 && (
                <details open>
                  <summary>Logical overview · {s.group_count} groups</summary>
                  <p>
                    Interface → subnet · counts include all pages. Select again
                    to collapse.
                  </p>
                  <div className="bar">
                    <button
                      aria-pressed={!filters.has('group')}
                      onClick={() => {
                        filters.delete('group')
                        apply(filters)
                        change(0)
                      }}
                    >
                      All groups
                    </button>
                    {s.groups.map((g) => (
                      <button
                        key={g.id}
                        aria-pressed={filters.get('group') === g.id}
                        onClick={() => {
                          if (filters.get('group') === g.id)
                            filters.delete('group')
                          else filters.set('group', g.id)
                          apply(filters)
                          change(0)
                        }}
                      >
                        {visible(g.instance)} · {visible(g.scope)} →{' '}
                        {visible(g.prefix || 'Interface evidence')} ({g.count})
                      </button>
                    ))}
                  </div>
                  {(s.group_count ?? 0) > s.groups.length && (
                    <p>
                      Largest 128 groups shown. Search to narrow the overview.
                    </p>
                  )}
                </details>
              )}
              {!s.items.length ? (
                <Empty>
                  {s.relationships
                    ? 'No matching relationships on this page.'
                    : 'No passive topology evidence yet.'}
                </Empty>
              ) : table ? (
                <Table
                  columns={[
                    'Scope',
                    'Relationship',
                    'Address or prefix',
                    'Via',
                    'Evidence',
                  ]}
                >
                  {s.items.map((e) => (
                    <tr key={inspectKey(e)}>
                      <td data-column="Scope">{visible(e.scope)}</td>
                      <td data-column="Relationship">
                        {e.kind} {e.identity && <Badge value={e.identity} />}
                      </td>
                      <td data-column="Address or prefix">
                        {visible(e.target)}
                      </td>
                      <td data-column="Via">{visible(e.via ?? '—')}</td>
                      <td data-column="Evidence">
                        <button
                          aria-pressed={e === selected}
                          onClick={() => select(e)}
                        >
                          Inspect {e.certainty}
                        </button>
                      </td>
                    </tr>
                  ))}
                </Table>
              ) : (
                <LogicalGraph
                  key={params.toString()}
                  links={s.items}
                  selected={selected}
                  select={select}
                />
              )}
              <Pager
                index={index}
                set={change}
                more={
                  (index + 1) * limit < s.total &&
                  (index + 1) * limit <= 1000000
                }
              />
              {selected && <Inspection edge={selected} />}
              {Object.keys(s.endpoints).length > 0 && (
                <div className="panel">
                  <h2>Configured application checks</h2>
                  <small>
                    Independent samples · Device association unknown
                  </small>
                  {Object.entries(s.endpoints).map(([name, sample]) => (
                    <p key={name}>
                      {visible(name)} ·{' '}
                      {sample ? (
                        <>
                          {sample.available ? 'Available' : 'Unavailable'} at{' '}
                          <Time value={sample.checked_at} /> ·{' '}
                          {sample.latency_ms} ms
                        </>
                      ) : (
                        'Unchecked'
                      )}
                    </p>
                  ))}
                </div>
              )}
            </>
          )
        }}
      </Panel>
      <Infrastructure />
    </Refresh>
  )
}
