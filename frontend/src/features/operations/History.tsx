import { useList } from './list'
import { Reconciliation } from './Reconciliation'
import { Link } from 'react-router-dom'
import { z } from 'zod'
import { Run } from '../../lib/api/contracts'
import { source, duration, timestamp } from '../../lib/display'
import { Badge, Panel, Table, Pager, type Ordering } from './Panels'
import { Heading, Time } from './Presentation'
export function Results({
  rows,
  ordering,
}: {
  rows: z.infer<typeof Run>[]
  ordering?: Ordering
}) {
  return (
    <Table
      ordering={ordering}
      fields={[
        'provider',
        'status',
        'started_at',
        'completed_at',
        'duration',
        'observation_count',
        '',
        'error_count',
      ]}
      columns={[
        'Provider',
        'Outcome',
        'Started',
        'Finished',
        'Duration',
        'Observations',
        'Reconciliation',
        'Errors',
      ]}
    >
      {rows.map((r) => (
        <tr key={r.discovery_run_id}>
          <td data-column="Provider">
            <Link to={'/history/' + r.discovery_run_id}>
              {source(r)} →
              <span className="sr-only">
                {' '}
                {timestamp(r.started_at)}
              </span>
            </Link>
          </td>
          <td data-column="Outcome">
            <Badge value={r.status} />
          </td>
          <td data-column="Started">
            <Time value={r.started_at} />
          </td>
          <td data-column="Finished">
            <Time value={r.completed_at} />
          </td>
          <td data-column="Duration">
            {duration(Date.parse(r.completed_at) - Date.parse(r.started_at))}
          </td>
          <td data-column="Observations">{r.observation_count}</td>
          <td data-column="Reconciliation">
            <Reconciliation counts={r.reconciliation} />
          </td>
          <td data-column="Errors">{r.error_count}</td>
        </tr>
      ))}
    </Table>
  )
}
const fields = {
  started_at: 'Started',
  completed_at: 'Finished',
  provider: 'Provider',
  status: 'Outcome',
  duration: 'Duration',
  observation_count: 'Observations',
  error_count: 'Errors',
}
const schema = z
  .object({ items: Run.array(), total: z.int() })
  .or(Run.array().transform((items) => ({ items, total: items.length })))
export function History() {
  const { index, set, params, size, filters, apply, ordering, limit } = useList(
    'history',
    'started_at',
    'desc',
  )
  params.set('paged', 'true')
  return (
    <div className="ops">
      <Heading
        title="Run history"
        description="Discovery outcomes and reconciliation counts"
      />
      <form
        className="bar"
        key={filters.toString()}
        onSubmit={(e) => {
          e.preventDefault()
          const q = new URLSearchParams()
          new FormData(e.currentTarget).forEach((v, k) => {
            if (v) q.set(k, String(v))
          })
          set(0)
          apply(q)
        }}
      >
        <input
          type="search"
          name="search"
          aria-label="Provider or outcome"
          placeholder="Provider or outcome"
          maxLength={128}
          defaultValue={filters.get('search') ?? ''}
        />
        <select aria-label="Sort by" name="sort" defaultValue={ordering.sort}>
          {Object.entries(fields).map(([v, k]) => (
            <option key={v} value={v}>
              {k}
            </option>
          ))}
        </select>
        <select
          aria-label="Direction"
          name="direction"
          defaultValue={ordering.direction}
        >
          <option value="desc">Descending</option>
          <option value="asc">Ascending</option>
        </select>
        <button className="primary">Apply filters</button>
      </form>
      <Panel
        title="Completed executions"
        path={'/discovery/runs?' + params}
        schema={schema}
      >
        {({ items, total }) => (
          <>
            {items.length ? (
              <Results rows={items} ordering={ordering} />
            ) : (
              'No records found.'
            )}
            <Pager
              size={size}
              index={index}
              set={set}
              more={(index + 1) * limit < total}
            >
              <span>{total} matching</span>
            </Pager>
          </>
        )}
      </Panel>
    </div>
  )
}
