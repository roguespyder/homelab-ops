import { useContext, useState, type ReactNode } from 'react'
import { IntervalContext } from './interval'
import { label } from '../../lib/display'
import { Empty, Time } from './Presentation'
import { RefreshCw } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import type { z } from 'zod'
import { read, page, size } from '../../lib/api/operations'

export function Badge({ value }: { value: string }) {
  return (
    <span className="badge" data-state={value}>
      {label(value)}
    </span>
  )
}
export function Panel<T>({
  schema,
  path,
  title,
  children,
}: {
  schema: z.ZodType<T>
  path: string
  title: string
  children: (value: T) => ReactNode
}) {
  const interval = useContext(IntervalContext)
  const q = useQuery({
    ...read(schema, path),
    refetchInterval: (query) => (query.state.error ? false : interval || false),
    refetchIntervalInBackground: false,
  })
  return (
    <section>
      <div className="bar">
        <h2 className="mr-auto">{title}</h2>
        {q.dataUpdatedAt > 0 && (
          <small>
            Updated{' '}
            <Time seconds value={new Date(q.dataUpdatedAt).toISOString()} />
          </small>
        )}
        <button
          aria-label={'Refresh ' + title}
          disabled={q.isFetching}
          onClick={() => q.refetch()}
        >
          <RefreshCw size={15} /> {q.isFetching ? 'Refreshing…' : 'Refresh'}
        </button>
      </div>
      {q.isError ? (
        <>
          <p role="alert">{q.error.message}</p>
          {interval > 0 && (
            <small>Auto refresh paused. Refresh manually to resume.</small>
          )}
        </>
      ) : q.isPending ? (
        <p role="status" className="skeleton">
          Loading…
        </p>
      ) : (
        children(q.data)
      )}
    </section>
  )
}
export function Pages<T>({
  schema,
  path,
  title,
  children,
}: {
  schema: z.ZodType<T[]>
  path: string
  title: string
  children: (rows: T[]) => ReactNode
}) {
  const [index, set] = useState(0)
  return (
    <Panel title={title} schema={schema} path={page(path, index)}>
      {(rows) => (
        <>
          {rows.length ? (
            children(rows.slice(0, size))
          ) : (
            <Empty>No records found.</Empty>
          )}
          {(index > 0 || rows.length > size) && (
            <Pager
              index={index}
              set={set}
              more={rows.length > size && index * size < 1000000}
            />
          )}
        </>
      )}
    </Panel>
  )
}
export function Table({
  columns,
  children,
}: {
  columns: string[]
  children: ReactNode
}) {
  return (
    <div className="overflow-x-auto" tabIndex={0}>
      <table>
        <thead>
          <tr>
            {columns.map((c) => (
              <th scope="col" key={c}>
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}
export function Pager({
  index,
  set,
  more,
  children,
}: {
  index: number
  set: (i: number) => void
  more: boolean
  children?: ReactNode
}) {
  return (
    <div className="bar justify-end">
      {children}
      <button disabled={!index} onClick={() => set(index - 1)}>
        Previous
      </button>
      <span>Page {index + 1}</span>
      <button disabled={!more} onClick={() => set(index + 1)}>
        Next
      </button>
    </div>
  )
}
