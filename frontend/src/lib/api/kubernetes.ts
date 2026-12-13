import { z } from 'zod'

export const statuses = z.enum([
  'healthy',
  'degraded',
  'unhealthy',
  'unknown',
  'stale',
])
export const assessment = z.object({ status: statuses, reason: z.string() })
export const counts = z.partialRecord(statuses, z.int().nonnegative())
