export interface HealthResponse {
  status: string
  service: string
  version: string
  timestamp: string
  simulated?: boolean
}

export type ApiConnectionState =
  | 'checking'
  | 'healthy'
  | 'degraded'
  | 'unavailable'
  | 'unknown'
