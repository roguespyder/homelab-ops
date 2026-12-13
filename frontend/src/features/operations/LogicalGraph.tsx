import { useRef, useState } from 'react'
import type { z } from 'zod'
import type { Relation } from '../../lib/api/contracts'
import { visible } from './visible'

type Edge = z.infer<typeof Relation>
const home = { x: 0, y: 0, k: 1 }
const colors = {
  observed: 'var(--color-ops-accent)',
  inferred: 'var(--secondary)',
  unknown: 'var(--color-ops-muted)',
}

export function LogicalGraph({
  links: input,
  selected,
  select,
}: {
  links: Edge[]
  selected?: Edge
  select: (edge: Edge) => void
}) {
  const [view, set] = useState(home)
  const drag = useRef<{ x: number; y: number } | null>(null)
  const scopeKey = (edge: Edge) =>
    JSON.stringify([edge.evidence[0].instance, edge.scope])
  const links = [...input].sort(
    (a, b) =>
      scopeKey(a).localeCompare(scopeKey(b)) ||
      (a.via ?? '').localeCompare(b.via ?? '') ||
      a.kind.localeCompare(b.kind),
  )
  const h = Math.max(240, links.length * 82 + 24)
  const zoom = (factor: number) =>
    set((v) => ({ ...v, k: Math.max(0.5, Math.min(5, v.k * factor)) }))
  const groups = new Map<string, number[]>()
  links.forEach((edge, i) => {
    const key = scopeKey(edge)
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key)!.push(i)
  })
  const y = (i: number) => h / 2 + (i - (links.length - 1) / 2) * 82
  function node(
    x: number,
    cy: number,
    title: string,
    label: string,
    edge: Edge,
    color: string,
  ) {
    const active = edge === selected
    return (
      <g
        transform={'translate(' + x + ' ' + cy + ')'}
        role="button"
        tabIndex={0}
        aria-label={title + ' ' + visible(label)}
        className="logical-node"
        onClick={() => select(edge)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            select(edge)
          }
        }}
      >
        <title>{visible(label)}</title>
        <rect
          x="-104"
          y="-30"
          width="208"
          height="60"
          rx="12"
          fill={active ? 'var(--color-ops-hover)' : 'var(--color-ops-surface)'}
          stroke={color}
          strokeWidth={active ? 3 : 1}
        />
        <circle cx="-86" cy="-10" r="4" fill={color} />
        <text x="-74" y="-6" fontSize="11" letterSpacing="1.3" fill={color}>
          {title.toUpperCase()}
        </text>
        <text x="-90" y="16" fontSize="14" fill="var(--color-ops-text)">
          {visible(label).length > 22
            ? visible(label).slice(0, 19) + '…'
            : visible(label)}
        </text>
      </g>
    )
  }
  return (
    <>
      <div className="bar">
        <span className="mr-auto">
          {groups.size} interface groups · {links.length} relationships on page
          · Drag to pan
        </span>
        <button aria-label="Zoom out" onClick={() => zoom(0.8)}>
          −
        </button>
        <output>{Math.round(view.k * 100)}%</output>
        <button aria-label="Zoom in" onClick={() => zoom(1.25)}>
          +
        </button>
        <button onClick={() => set(home)}>Fit to view</button>
      </div>
      <svg
        role="group"
        aria-label="Logical network graph"
        viewBox={'0 0 840 ' + h}
        className="logical-map"
        onPointerDown={(e) => {
          if ((e.target as Element).closest('[role=button]')) return
          e.currentTarget.setPointerCapture(e.pointerId)
          drag.current = { x: e.clientX, y: e.clientY }
        }}
        onLostPointerCapture={() => {
          drag.current = null
        }}
        onPointerMove={(e) => {
          const start = drag.current
          if (!start) return
          const scale = e.currentTarget.getScreenCTM()?.a || 1
          const dx = (e.clientX - start.x) / scale,
            dy = (e.clientY - start.y) / scale
          drag.current = { x: e.clientX, y: e.clientY }
          set((v) => ({ ...v, x: v.x + dx, y: v.y + dy }))
        }}
      >
        <g
          transform={`translate(${420 + view.x} ${h / 2 + view.y}) scale(${view.k}) translate(-420 ${-h / 2})`}
        >
          {[...groups].map(([key, indices]) => {
            const first = links[indices[0]]
            const center = (y(indices[0]) + y(indices.at(-1)!)) / 2
            return (
              <g key={key}>
                <rect
                  x="5"
                  y={y(indices[0]) - 39}
                  width="830"
                  height={indices.length * 82 - 4}
                  rx="12"
                  fill="var(--color-ops-sidebar)"
                  fillOpacity=".5"
                  stroke="var(--color-ops-border)"
                />

                {indices.map((i) => {
                  const edge = links[i],
                    color = colors[edge.certainty]
                  const peers = edge.via
                    ? indices.filter(
                        (j) =>
                          links[j].via === edge.via &&
                          links[j].kind === edge.kind,
                      )
                    : [i]
                  const mid = (y(peers[0]) + y(peers.at(-1)!)) / 2
                  const shared =
                    peers.find((j) => links[j] === selected) ?? peers[0]
                  return (
                    <g key={i}>
                      {edge.certainty !== 'unknown' && (
                        <path
                          d={`M 226 ${center} C 280 ${center}, 260 ${mid}, 316 ${mid} ${edge.via ? 'M' : 'L'} 524 ${mid} C 570 ${mid}, 566 ${y(i)}, 614 ${y(i)}`}
                          fill="none"
                          stroke={color}
                          strokeWidth={edge === selected ? 3 : 1.6}
                          strokeDasharray={
                            edge.certainty === 'inferred' ? '7 5' : undefined
                          }
                        />
                      )}
                      {edge.via &&
                        i === peers[0] &&
                        node(
                          420,
                          mid,
                          edge.kind === 'membership' ? 'Subnet' : 'Gateway',
                          edge.via,
                          links[shared],
                          edge.kind === 'membership'
                            ? colors.inferred
                            : 'var(--warning)',
                        )}
                      {node(
                        718,
                        y(i),
                        edge.kind === 'neighbor'
                          ? (edge.identity ?? 'Neighbor') + ' device'
                          : edge.kind === 'route' && edge.evidence[0].route_type
                            ? visible(edge.evidence[0].route_type).slice(
                                0,
                                13,
                              ) + ' route'
                            : edge.kind,
                        edge.target,
                        edge,
                        color,
                      )}
                    </g>
                  )
                })}
                {first.certainty !== 'unknown' &&
                  node(
                    122,
                    center,
                    'Interface scope',
                    first.scope,
                    indices
                      .map((i) => links[i])
                      .find((edge) => edge === selected) ?? first,
                    'var(--positive)',
                  )}
              </g>
            )
          })}
        </g>
      </svg>
      <div className="bar">
        <span className="text-cyan-300">━ Observed</span>
        <span className="text-violet-300">┄ Inferred membership</span>
        <span className="text-amber-300">● Gateway</span>
        <span>Unlinked · unknown scope</span>
      </div>
    </>
  )
}
