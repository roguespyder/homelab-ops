import { apiRequest } from './client'
import type { HealthResponse } from '../../types/api'

function isHealthResponse(
  value: unknown,
): value is HealthResponse {
  if (typeof value !== 'object' || value === null) {
    return false
  }

  const health = value as Record<string, unknown>

  return (
    typeof health.status === 'string' &&
    typeof health.service === 'string' &&
    typeof health.version === 'string' &&
    typeof health.timestamp === 'string' &&
    Number.isFinite(Date.parse(health.timestamp))
  )
}

export async function getApiHealth(
  signal?: AbortSignal,
): Promise<HealthResponse> {
  const response = await apiRequest<unknown>(
    '/health',
    {
      signal,
      cache: 'no-store',
    },
  )

  if (!isHealthResponse(response)) {
    throw new Error('Invalid API health response')
  }

  return response
}
