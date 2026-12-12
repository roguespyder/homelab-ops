import { Link } from 'react-router-dom'
import type { z } from 'zod'
import { Run } from '../../lib/api/contracts'
import { Badge, Pages, Table } from './Panels'
export function Results({ rows }: { rows: z.infer<typeof Run>[] }) {
  return (
    <Table
      columns={[
        'Provider / Instance',
        'Outcome',
        'Observations',
        'Errors',
        'Started / Finished',
        'Duration',
      ]}
    >
      {rows.map((r) => (
        <tr key={r.discovery_run_id}>
          <td>
            {r.provider_id} / {r.provider_instance_id}
            <small>
              <Link to={'/history/' + r.discovery_run_id}>
                {r.discovery_run_id}
              </Link>
            </small>
          </td>
          <td>
            <Badge value={r.status} />
          </td>
          <td>{r.observation_count}</td>
          <td>{r.error_count}</td>
          <td>
            {r.started_at}
            <small>{r.completed_at}</small>
          </td>
          <td>{Date.parse(r.completed_at) - Date.parse(r.started_at)} ms</td>
        </tr>
      ))}
    </Table>
  )
}
export function History() {
  return (
    <div className="ops">
      <h1>Run history</h1>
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
