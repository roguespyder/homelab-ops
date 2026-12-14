import { Section } from './Section'
import { useLocation } from 'react-router-dom'
import { sizes } from './list'
import {
  useLayoutEffect,
  useRef,
  useContext,
  useState,
  type ReactNode,
} from 'react'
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
  initial,
  summary,
  related,
}: {
  initial?: boolean
  summary?: (value: T) => ReactNode
  related?: (value: T) => ReactNode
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
  const data = q.data
  const count =
    data &&
    typeof data === 'object' &&
    'total' in data &&
    typeof data.total === 'number'
      ? data.total
      : undefined
  return (
    <>
      <Section
        initial={initial}
        title={title}
        summary={
          q.isError
            ? 'Update failed'
            : data !== undefined && summary
              ? summary(data)
              : count !== undefined
                ? count + ' records'
                : null
        }
        actions={
          <>
            {q.dataUpdatedAt > 0 && (
              <small>
                Updated <Time value={new Date(q.dataUpdatedAt).toISOString()} />
              </small>
            )}
            <button
              aria-label={'Refresh ' + title}
              disabled={q.isFetching}
              aria-busy={q.isFetching}
              onClick={() => q.refetch()}
            >
              <RefreshCw size={15} /> Refresh
            </button>
          </>
        }
      >
        {q.isError && (
          <>
            <p role="alert">{q.error.message}</p>
            {interval > 0 && (
              <small>Auto refresh paused. Refresh manually to resume.</small>
            )}
          </>
        )}
        {q.isPending && (
          <p role="status" className="skeleton">
            Loading…
          </p>
        )}
        {q.data !== undefined && children(q.data)}
      </Section>
      {data !== undefined && related?.(data)}
    </>
  )
}
export function Pages<T>({
  schema,
  path,
  title,
  children,
  initial,
}: {
  initial?: boolean
  schema: z.ZodType<T[]>
  path: string
  title: string
  children: (rows: T[]) => ReactNode
}) {
  const [index, set] = useState(0)
  return (
    <Panel
      title={title}
      initial={initial}
      schema={schema}
      path={page(path, index)}
      summary={(rows) =>
        rows.length
          ? 'Showing ' +
            (index * size + 1) +
            '–' +
            (index * size + Math.min(size, rows.length)) +
            (rows.length > size ? ' · more available' : '')
          : 'Empty'
      }
    >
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
export type Ordering = {
  sort: string
  direction: string
  change: (field: string) => void
}

export function SortHeading({
  field,
  ordering,
  children,
}: {
  field?: string
  ordering?: Ordering
  children: ReactNode
}) {
  const active = ordering && field === ordering.sort
  const asc = ordering?.direction === 'asc'
  return (
    <th
      scope="col"
      aria-sort={active ? (asc ? 'ascending' : 'descending') : undefined}
    >
      {field && ordering ? (
        <button
          type="button"
          className="sort-heading"
          onClick={() => ordering.change(field)}
        >
          {children}
          <span aria-hidden>{active ? (asc ? '↑' : '↓') : '↕'}</span>
        </button>
      ) : (
        children
      )}
    </th>
  )
}

export function Table({
  fields,
  ordering,
  columns,
  children,
}: {
  fields?: string[]
  ordering?: Ordering
  columns: string[]
  children: ReactNode
}) {
  const frame = useRef<HTMLDivElement>(null)
  const { search } = useLocation()
  useLayoutEffect(() => {
    const element = frame.current!
    const table = element.querySelector('table')!
    const filters = element.closest('.ops')?.querySelector('form.bar')
    let frameWidth = 0
    let tableWidth = 0
    let filterHeight = 0
    let scheduled = false
    const measure = () => {
      scheduled = false
      // Measure table demand while it is unconstrained by its own scrolling
      // mode. Otherwise a scroll container can shrink the table and report a
      // false fit, causing ResizeObserver to oscillate between both modes.
      const wasWide = element.classList.contains('wide')
      if (wasWide) {
        element.classList.remove('wide')
        // Force style and layout to reflect the unconstrained state before
        // reading scrollWidth; otherwise it can still describe the old mode.
        table.getBoundingClientRect()
      }
      const wide = table.scrollWidth > element.clientWidth
      if (wasWide) element.classList.add('wide')
      element.classList.toggle('wide', wide)
      element.classList.toggle('fits', !wide && element.clientWidth > 0)
      element.style.setProperty(
        '--filters',
        (filters?.clientHeight ?? 0) + 'px',
      )
    }
    const schedule = () => {
      if (scheduled) return
      scheduled = true
      requestAnimationFrame(measure)
    }
    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        if (entry.target === element && entry.contentRect.width !== frameWidth) {
          frameWidth = entry.contentRect.width
          schedule()
        } else if (entry.target === table && entry.contentRect.width !== tableWidth) {
          tableWidth = entry.contentRect.width
          schedule()
        } else if (entry.target === filters && filters && entry.contentRect.height !== filterHeight) {
          filterHeight = entry.contentRect.height
          schedule()
        }
      }
    })
    observer.observe(element)
    observer.observe(table)
    if (filters) observer.observe(filters)
    const mutationObserver = new MutationObserver(schedule)
    mutationObserver.observe(table, { childList: true, subtree: true, characterData: true })
    const fonts = document.fonts
    fonts.addEventListener('loadingdone', schedule)
    schedule()
    return () => {
      observer.disconnect()
      mutationObserver.disconnect()
      fonts.removeEventListener('loadingdone', schedule)
    }
  }, [search])
  return (
    <div className="table-frame" ref={frame} tabIndex={0}>
      <table>
        <thead>
          <tr>
            {columns.map((c, i) => (
              <SortHeading key={c} field={fields?.[i]} ordering={ordering}>
                {c}
              </SortHeading>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}
export function Pager({
  size,
  index,
  set,
  more,
  children,
}: {
  size?: { limit: number; resize: (n: number) => void }
  index: number
  set: (i: number) => void
  more: boolean
  children?: ReactNode
}) {
  return (
    <div className="bar justify-end">
      {size && (
        <label className="mr-auto">
          Rows{' '}
          <select
            aria-label="Rows"
            value={size.limit}
            onChange={(e) => size.resize(Number(e.target.value))}
          >
            {sizes.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
      )}
      {children}
      <button disabled={!index} onClick={() => set(index - 1)}>
        Previous
      </button>
      <span>Page {index + 1}</span>
      <button
        disabled={!more || (!!size && (index + 1) * size.limit > 1000000)}
        onClick={() => set(index + 1)}
      >
        Next
      </button>
    </div>
  )
}
