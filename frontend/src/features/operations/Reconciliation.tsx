import type { z } from 'zod'
import type { Run } from '../../lib/api/contracts'

export function Reconciliation({
  counts,
}: {
  counts: z.infer<typeof Run>['reconciliation']
}) {
  if (!counts) return <>Counts unavailable</>
  return (
    <>
      Reconciled {counts.reconciled} · Unresolved {counts.unresolved} · Conflicts{' '}
      {counts.conflicting}
    </>
  )
}
