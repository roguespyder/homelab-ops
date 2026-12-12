import { useState, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import type { z } from 'zod'
import { read, page, size } from '../../lib/api/operations'

export function Badge({ value }: { value: string }) {
  return (
    <span className="badge" data-state={value}>
      {value}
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
  const q = useQuery(read(schema, path))
  return (
    <section>
      <div className="bar">
        <h2 className="mr-auto">{title}</h2>
        {q.dataUpdatedAt > 0 && (
          <small>
            Updated {new Date(q.dataUpdatedAt).toLocaleTimeString()}
          </small>
        )}
        <button
          aria-label={'Refresh ' + title}
          disabled={q.isFetching}
          onClick={() => q.refetch()}
        >
          Refresh
        </button>
      </div>
      {q.isError ? (
        <p role="alert">{q.error.message}</p>
      ) : q.isPending ? (
        <p role="status">Loading…</p>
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
  filters,
  children,
}: {
  schema: z.ZodType<T[]>
  path: string
  title: string
  filters?: string
  children: (rows: T[]) => ReactNode
}) {
  const [index, set] = useState(0)
  return (
    <Panel title={title} schema={schema} path={page(path, index, filters)}>
      {(rows) => (
        <>
          {rows.length ? (
            children(rows.slice(0, size))
          ) : (
            <p>No records found.</p>
          )}
          <div className="bar">
            <button disabled={!index} onClick={() => set(index - 1)}>
              Previous
            </button>
            Page {index + 1}
            <button
              disabled={rows.length <= size || index * size >= 1000000}
              onClick={() => set(index + 1)}
            >
              Next
            </button>
          </div>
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
