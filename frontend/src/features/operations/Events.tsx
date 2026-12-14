import { z } from 'zod'
import { Run } from '../../lib/api/contracts'
import { source, timestamp } from '../../lib/display'
import { Heading } from './Presentation'
import { Panel } from './Panels'
import { Link } from 'react-router-dom'

const runs = z.array(Run)

export function Events() {
  return <div className="ops">
    <Heading title="Infrastructure events" description="Recorded discovery run outcomes. This feed does not represent provider alerts or a general audit log." />
    <Panel title="Recent discovery activity" path="/discovery/runs?limit=50&offset=0" schema={runs}>
      {(items) => items.length ? <ol className="grid gap-3">
        {items.map((run) => <li key={run.discovery_run_id} className="rounded border border-ops-border p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>{source(run)} completed with {run.status}</span>
            <time dateTime={run.completed_at}>{timestamp(run.completed_at)}</time>
          </div>
          <p className="text-sm text-ops-muted">{run.observation_count} observations; {run.error_count} errors</p>
          <Link to={'/history/' + run.discovery_run_id}>View run details →</Link>
        </li>)}
      </ol> : <p>No discovery activity has been recorded.</p>}
    </Panel>
  </div>
}
