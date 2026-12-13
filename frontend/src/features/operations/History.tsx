import { Reconciliation } from './Reconciliation'
import { Link } from 'react-router-dom'
import type { z } from 'zod'
import { Run } from '../../lib/api/contracts'
import { source, duration } from '../../lib/display'
import { Badge, Pages, Table } from './Panels'
import { Heading, Time } from './Presentation'
export function Results({
  rows,
  recent = false,
}: {
  rows: z.infer<typeof Run>[]
  recent?: boolean
}) {
  return (
    <Table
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
                {new Date(r.started_at).toLocaleString()}
              </span>
            </Link>
          </td>
          <td data-column="Outcome">
            <Badge value={r.status} />
          </td>
          <td data-column="Started">
            <Time seconds value={r.started_at} relative={recent} />
          </td>
          <td data-column="Finished">
            <Time seconds value={r.completed_at} />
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
export function History() {
  return (
    <div className="ops">
      <Heading title="Run history" />
      <Pages
        title="Completed executions"
        path="/discovery/runs"
        schema={Run.array()}
      >
        {(rows) => <Results rows={rows} />}
      </Pages>
    </div>
  )
}
