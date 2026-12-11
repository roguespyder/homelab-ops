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
    timeoutMs = DEFAULT_TIMEOUT_MS,
    signal,
    headers,
    ...requestOptions
  } = options

  const timeoutSignal = AbortSignal.timeout(timeoutMs)

  const requestSignal = signal
    ? AbortSignal.any([signal, timeoutSignal])
    : timeoutSignal

  const normalizedPath = path.startsWith('/')
    ? path
    : `/${path}`

  const requestHeaders = new Headers(headers)

  if (!requestHeaders.has('Accept')) {
    requestHeaders.set('Accept', 'application/json')
  }

  const response = await fetch(
    `${API_BASE_PATH}${normalizedPath}`,
    {
      ...requestOptions,
      signal: requestSignal,
      headers: requestHeaders,
    },
  )

  if (!response.ok) {
    throw new ApiError(
      `API request failed: HTTP ${response.status}`,
      response.status,
    )
  }

  return (await response.json()) as T
}
