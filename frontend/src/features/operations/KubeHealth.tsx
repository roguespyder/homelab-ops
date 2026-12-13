import { Link } from 'react-router-dom'
import type { z } from 'zod'
import { assessment, statuses } from '../../lib/api/kubernetes'
import { label } from '../../lib/display'
import { Badge } from './Panels'

export function Health({ value }: { value?: z.infer<typeof assessment> }) {
  return (
    value && (
      <div className="bar">
        <Badge value={value.status} />
        <span>{value.reason}</span>
      </div>
    )
  )
}

export function HealthFilter({ params }: { params: URLSearchParams }) {
  return (
    <select
      name="status"
      aria-label="Health assessment"
      defaultValue={params.get('status') ?? ''}
    >
      <option value="">All health states</option>
      {statuses.options.map((k) => (
        <option key={k} value={k}>
          {label(k)}
        </option>
      ))}
    </select>
  )
}

export function HealthCounts({
  values,
  path,
}: {
  values: Record<string, number>
  path?: string
}) {
  return (
    <div className="bar">
      {statuses.options.map((k) => {
        const text = (values[k] ?? 0) + ' ' + k
        return path && values[k] ? (
          <Link key={k} to={path + '?status=' + k}>
            {text}
          </Link>
        ) : (
          <span className="badge" data-state={k} key={k}>
            {text}
          </span>
        )
      })}
    </div>
  )
}

export function ClusterLinks({ instance }: { instance: string }) {
  return (
    <div className="bar">
      {['compute', 'workloads', 'applications'].map((path) => (
        <Link
          key={path}
          to={'/' + path + '?instance=' + encodeURIComponent(instance)}
        >
          {path === 'compute' ? 'Cluster nodes' : label(path)}
        </Link>
      ))}
    </div>
  )
}

export function Historical() {
  return (
    <p>
      Historical inventory only. This identity is absent from the latest
      snapshot. Check collection coverage and observation history.
    </p>
  )
}
