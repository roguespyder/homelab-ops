import { useQuery } from '@tanstack/react-query'
import { getApiHealth } from '../lib/api/health'
import type { ApiConnectionState } from '../types/api'

const HEALTH_POLL_INTERVAL_MS = 10_000

export function useApiHealth() {
  const query = useQuery({
    queryKey: ['platform', 'api', 'health'],
    queryFn: ({ signal }) => getApiHealth(signal),
    refetchInterval: HEALTH_POLL_INTERVAL_MS,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
    staleTime: HEALTH_POLL_INTERVAL_MS,
    retry: false,
    networkMode: 'always',
  })

  let connectionState: ApiConnectionState = 'unknown'

  if (query.isError) {
    connectionState = 'unavailable'
  } else if (query.isPending) {
    connectionState = 'checking'
  } else if (query.data?.status === 'healthy') {
    connectionState = 'healthy'
  } else if (query.data?.status === 'degraded') {
    connectionState = 'degraded'
  }

  return {
    ...query,
    connectionState,
  }
}
