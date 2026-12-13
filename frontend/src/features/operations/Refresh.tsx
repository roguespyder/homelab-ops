import { useState, type ReactNode } from 'react'
import { IntervalContext } from './interval'
import { Heading } from './Presentation'
const options = [0, 15, 30, 60]
const key = 'ops.refresh'

export function Refresh({
  title,
  description,
  action,
  children,
}: {
  title: string
  description: string
  action?: ReactNode
  children: ReactNode
}) {
  const [seconds, set] = useState(() => {
    const n = Number(localStorage.getItem(key))
    return options.includes(n) ? n : 0
  })
  return (
    <IntervalContext.Provider value={seconds * 1000}>
      <div className="ops">
        <Heading title={title} description={description}>
          {action}
          <label className="refresh-control">
            Auto refresh{' '}
            <select
              value={seconds}
              onChange={(e) => {
                set(Number(e.target.value))
                localStorage.setItem(key, e.target.value)
              }}
            >
              {options.map((n) => (
                <option key={n} value={n}>
                  {n ? n + ' seconds' : 'Off'}
                </option>
              ))}
            </select>
          </label>
        </Heading>
        {children}
      </div>
    </IntervalContext.Provider>
  )
}
