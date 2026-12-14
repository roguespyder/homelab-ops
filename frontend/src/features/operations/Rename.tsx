import { Pencil } from 'lucide-react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import type { z } from 'zod'
import { NameUpdate, type Asset } from '../../lib/api/contracts'
import { request } from '../../lib/api/operations'

/** The parent remounts this editor when the revision changes. A conflict
 * requires a fresh read, never an automatic retry against a different name. */
export function Rename({ asset: a }: { asset: z.infer<typeof Asset> }) {
  const client = useQueryClient()
  const [editing, edit] = useState(false)
  const [name, set] = useState(a.alias ?? '')
  const update = useMutation({
    retry: false,
    mutationFn: (alias: string | null) =>
      request(NameUpdate, '/inventory/assets/' + a.id + '/display-name', {
        method: 'POST',
        body: JSON.stringify({ alias, revision: a.revision }),
      }),
    onSuccess: async () => {
      edit(false)
      await client.invalidateQueries({
        predicate: (q) =>
          q.queryKey[0] === 'ops' &&
          /^\/(inventory\/(assets|nodes)|network\/)/.test(
            String(q.queryKey[1]),
          ),
      })
    },
  })
  if (!a.editable)
    return a.network_key ? (
      <small>
        Renaming requires an unambiguous scoped MAC or verified identity.
      </small>
    ) : null
  if (!editing)
    return (
      <button
        disabled={update.isPending}
        onClick={() => {
          update.reset()
          edit(true)
        }}
      >
        <Pencil size={14} />
        Edit display name
      </button>
    )
  return (
    <form
      className="rename"
      onSubmit={(event) => {
        event.preventDefault()
        if (name.trim() && !update.isPending) update.mutate(name.trim())
      }}
    >
      <label>
        Display name{' '}
        <input
          maxLength={80}
          required
          value={name}
          onChange={(event) => set(event.target.value)}
        />
      </label>
      <button className="primary" disabled={update.isPending || !name.trim()}>
        Save name
      </button>
      {a.alias && (
        <button
          type="button"
          disabled={update.isPending}
          onClick={() => update.mutate(null)}
        >
          Clear alias
        </button>
      )}
      <button
        type="button"
        disabled={update.isPending}
        onClick={() => {
          set(a.alias ?? '')
          edit(false)
        }}
      >
        Cancel
      </button>
      <small>
        Discovered · {a.discovered_name}. Display only. Keep secrets out of
        names.
      </small>
      {update.error && <p role="alert">{update.error.message}</p>}
    </form>
  )
}
