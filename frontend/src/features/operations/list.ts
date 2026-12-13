import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'

export const sizes = [10, 25, 50, 100]

export function useList(name: string, initial = 'name', fallback = 'asc') {
  const [filters, apply] = useSearchParams()
  const [index, set] = useState(0)
  const key = 'ops.rows.' + name
  const [limit, resize] = useState(() => {
    const n = Number(localStorage.getItem(key))
    return sizes.includes(n) ? n : 10
  })
  const params = new URLSearchParams(filters)
  params.set('limit', String(limit))
  params.set('offset', String(index * limit))
  const sort = filters.get('sort') || initial
  const direction = filters.get('direction') || fallback
  function change(field: string) {
    const q = new URLSearchParams(filters)
    q.set('sort', field)
    q.set('direction', field === sort && direction === 'asc' ? 'desc' : 'asc')
    set(0)
    apply(q)
  }
  return {
    filters,
    apply,
    index,
    set,
    limit,
    params,
    ordering: { sort, direction, change },
    size: {
      limit,
      resize: (n: number) => {
        set(0)
        resize(n)
        localStorage.setItem(key, String(n))
      },
    },
  }
}
