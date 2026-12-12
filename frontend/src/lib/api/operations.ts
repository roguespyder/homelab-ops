import { z } from 'zod'
import { apiRequest } from './client'
import { State, type ProviderKey, type Pagination } from './contracts'
export async function request<T>(
  schema: z.ZodType<T>,
  path: string,
  options: RequestInit,
) {
  const result = schema.safeParse(await apiRequest(path, options))
  if (!result.success) throw new Error('Invalid API response')
  return result.data
}
export function read<T>(schema: z.ZodType<T>, path: string) {
  return {
    queryKey: ['ops', path],
    queryFn: ({ signal }: { signal: AbortSignal }) =>
      request(schema, path, { signal }),
    retry: false,
    staleTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  }
}
export function submit(provider: ProviderKey) {
  return request(State, '/discovery/runs', {
    method: 'POST',
    body: JSON.stringify(provider),
  })
}
export function cancel(id: string) {
  return request(State, '/discovery/runs/' + id + '/cancel', { method: 'POST' })
}
export const size = 5
export function page(path: string, index: number, filters = '') {
  const params: Pagination = { limit: size + 1, offset: index * size }
  return (
    path +
    '?limit=' +
    params.limit +
    '&offset=' +
    params.offset +
    (filters ? '&' + filters : '')
  )
}
