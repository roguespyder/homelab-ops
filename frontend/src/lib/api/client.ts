const API_BASE_PATH = '/api/v1'
const DEFAULT_TIMEOUT_MS = 5_000

export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

interface ApiRequestOptions extends RequestInit {
  timeoutMs?: number
}

export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<T> {
  const {
    timeoutMs = path.startsWith('/telemetry/') ? 35000 : DEFAULT_TIMEOUT_MS,
    signal,
    headers,
    ...requestOptions
  } = options

  const timeoutSignal = AbortSignal.timeout(timeoutMs)

  const requestSignal = signal
    ? AbortSignal.any([signal, timeoutSignal])
    : timeoutSignal

  const normalizedPath = path.startsWith('/') ? path : `/${path}`

  const requestHeaders = new Headers(headers)

  if (!requestHeaders.has('Accept')) {
    requestHeaders.set('Accept', 'application/json')
  }

  requestHeaders.set('X-Ops', '1')
  requestHeaders.set('Content-Type', 'application/json')
  try {
    const response = await fetch(API_BASE_PATH + normalizedPath, {
      ...requestOptions,
      signal: requestSignal,
      headers: requestHeaders,
      redirect: 'error',
      mode: 'same-origin',
    })
    const messages: Record<number, string> = {
      401: 'Authentication required',
      403: 'Operations or provider disabled',
      404: 'Resource not found',
      409: 'Instance busy or run state changed. Refresh to check.',
      422: 'Invalid request',
      502: 'Backend unavailable',
      503: 'Service unavailable',
    }
    if (!response.ok)
      throw new ApiError(
        messages[response.status] ?? 'HTTP ' + response.status,
        response.status,
      )
    if (options.method === 'POST' && response.status !== 202)
      throw new ApiError('Unexpected acceptance response', response.status)
    return await response.json()
  } catch (error) {
    if (error instanceof ApiError) throw error
    throw new ApiError(
      signal?.aborted
        ? 'Request cancelled'
        : timeoutSignal.aborted
          ? 'Request timed out'
          : error instanceof SyntaxError
            ? 'Invalid or empty response'
            : 'Backend unavailable',
      0,
    )
  }
}
