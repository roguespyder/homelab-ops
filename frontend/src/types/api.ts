export interface HealthResponse {
  status: string
  service: string
  version: string
  timestamp: string
}

export type ApiConnectionState =
  | 'checking'
  | 'healthy'
  | 'degraded'
  | 'unavailable'
  | 'unknown'
