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

/** Callers can shorten the route budget and still cancel an obsolete read. */
interface ApiRequestOptions extends RequestInit {
  timeoutMs?: number
}

/** Send same-origin JSON and surface stable errors without echoing server bodies. */
export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<T> {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  const asking = normalizedPath === '/intelligence/ask'
  const conversationTurn = /\/intelligence\/conversations\/[\da-f-]+\/messages$/.test(normalizedPath)
  const conversationCreate = normalizedPath === '/intelligence/conversations'
  const providerSettings = normalizedPath.startsWith('/intelligence/configuration')
  const inferenceTurn = asking || conversationTurn
  const {
    timeoutMs = inferenceTurn
      ? 310000
      : normalizedPath.startsWith('/telemetry/')
        ? 35000
        : providerSettings ? 9000 : DEFAULT_TIMEOUT_MS,
    signal,
    headers,
    ...requestOptions
  } = options

  const timeoutSignal = AbortSignal.timeout(timeoutMs)

  const requestSignal = signal
    ? AbortSignal.any([signal, timeoutSignal])
    : timeoutSignal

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
      409: normalizedPath.endsWith('/display-name')
        ? 'Name or identity changed. Refresh the device overview before editing.'
        : normalizedPath.startsWith('/intelligence/conversations/')
          ? 'This turn or action is no longer available, or another operation is in progress. Refresh to check.'
          : 'Instance busy or run state changed. Refresh to check.',
      422: 'Invalid request',
      502: 'Backend unavailable',
      503: 'Service unavailable',
    }
    if (!response.ok)
      throw new ApiError(
        messages[response.status] ?? 'HTTP ' + response.status,
        response.status,
      )
    // Questions return an answer immediately in this response. Discovery
    // still has to acknowledge a background job before the UI polls for it.
    if (
      options.method === 'POST' &&
      response.status !==
        (asking || conversationTurn || providerSettings || normalizedPath.endsWith('/display-name') || normalizedPath === '/integrations/check'
          ? 200
          : normalizedPath === '/network-discovery/networks'
            ? 201
            : normalizedPath.includes('/network-discovery/') && normalizedPath.endsWith('/scan')
              ? 200
              : normalizedPath.includes('/network-discovery/devices/')
                ? 204
          : conversationCreate
            ? 201
            : 202)
    )
      throw new ApiError('Unexpected acceptance response', response.status)
    if (response.status === 204) return undefined as T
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
