import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  ArrowUpRight,
  Box,
  Check,
  Cloud,
  Heart,
  Pin,
  Plus,
  RefreshCw,
  Search,
  Server,
  Wifi,
  X,
} from 'lucide-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { z } from 'zod'
import { read } from '../../lib/api/operations'
import { apiRequest } from '../../lib/api/client'
import { Link } from 'react-router-dom'
import { Panel } from '../operations/Panels'
import { Distribution } from '../../components/ui/Indicators'
import { Results } from '../operations/History'
import { Empty } from '../operations/Presentation'
import { ServiceIcon, ServiceIconOptions } from './ServiceIcon'
import { ServiceMenu } from './ServiceMenu'
import { Summary, Run } from '../../lib/api/contracts'

const browserUrl = z.string().refine((value) => {
  if (!value) return true
  try {
    const url = new URL(value)
    return (
      ['http:', 'https:'].includes(url.protocol) &&
      !url.username &&
      !url.password
    )
  } catch {
    return false
  }
})
const ServiceSchema = z.object({
  id: z.string(),
  name: z.string(),
  url: browserUrl,
  category: z.string(),
  description: z.string(),
  icon: z.string(),
  favorite: z.boolean(),
  pinned: z.boolean(),
  hidden: z.boolean().default(false),
  order: z.number().default(0),
  source: z.enum(['manual', 'kubernetes']).default('manual'),
  hostname: z.string().default(''),
  tags: z.array(z.string()).default([]),
  health_target: z.string().default(''),
  endpoint_type: z.enum(['browser', 'api', 'internal']).default('browser'),
})
type Service = z.infer<typeof ServiceSchema>
const HealthSchema = z.record(
  z.string(),
  z.object({ available: z.boolean(), checked_at: z.string() }).nullable(),
)
type HealthEvidence = z.infer<typeof HealthSchema>
const legacyKey = 'roguespyder.dashboard.services.v1'
const path = '/dashboard/services'
const defaultServicesQuery = read(ServiceSchema.array(), path)
const internalServicesQuery = read(ServiceSchema.array(), path + '?include_internal=true')
function legacyServices() {
  try {
    return ServiceSchema.array().parse(
      JSON.parse(localStorage.getItem(legacyKey) || '[]'),
    )
  } catch {
    return []
  }
}
function ServiceDialog({
  initial,
  close,
  save,
  health,
  busy,
  problem,
}: {
  busy: boolean
  problem: string
  initial?: Service
  health: HealthEvidence
  close: () => void
  save: (service: Service) => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const nameInput = useRef<HTMLInputElement>(null)
  useEffect(() => {
    const element = dialog.current
    const trigger = document.activeElement
    element?.showModal()
    nameInput.current?.focus()
    return () => {
      element?.close()
      if (trigger instanceof HTMLElement) trigger.focus()
    }
  }, [])
  const [name, setName] = useState(initial?.name || '')
  const [url, setUrl] = useState(initial?.url || '')
  const [category, setCategory] = useState(initial?.category || 'Applications')
  const [description, setDescription] = useState(initial?.description || '')
  const [icon, setIcon] = useState(initial?.icon || 'auto')
  const [customIcon, setCustomIcon] = useState(
    initial?.icon.startsWith('custom:') ? initial.icon.slice(7) : '',
  )
  const [rasterIcon, setRasterIcon] = useState(
    initial?.icon.startsWith('png:') ? initial.icon : '',
  )
  const [iconLoading, setIconLoading] = useState(false)
  const [endpointKind, setEndpointKind] = useState(
    initial?.endpoint_type || 'browser',
  )
  const [healthTarget, setHealthTarget] = useState(initial?.health_target || '')
  const [hostname, setHostname] = useState(initial?.hostname || '')
  const [tags, setTags] = useState(initial?.tags?.join(', ') || '')
  const [error, setError] = useState('')
  async function uploadIcon(file?: File) {
    if (!file) return
    setError('')
    setIconLoading(true)
    try {
      if (
        !['image/png', 'image/jpeg', 'image/webp'].includes(file.type) ||
        file.size > 1024 * 1024
      )
        throw new Error('Choose a PNG, JPEG or WebP under 1 MB.')
      const signature = new Uint8Array(await file.slice(0, 12).arrayBuffer())
      const png =
        signature[0] === 137 &&
        signature[1] === 80 &&
        signature[2] === 78 &&
        signature[3] === 71
      const jpeg =
        signature[0] === 255 && signature[1] === 216 && signature[2] === 255
      const webp =
        String.fromCharCode(...signature.slice(0, 4)) === 'RIFF' &&
        String.fromCharCode(...signature.slice(8, 12)) === 'WEBP'
      if (!(png || jpeg || webp)) throw new Error('Unsupported image format.')
      const bitmap = await createImageBitmap(file)
      try {
        const canvas = document.createElement('canvas')
        canvas.width = canvas.height = 32
        const scale = Math.min(32 / bitmap.width, 32 / bitmap.height)
        const width = bitmap.width * scale
        const height = bitmap.height * scale
        canvas
          .getContext('2d')
          ?.drawImage(
            bitmap,
            (32 - width) / 2,
            (32 - height) / 2,
            width,
            height,
          )
        const data = 'png:' + canvas.toDataURL('image/png').split(',')[1]
        if (data.length > 4096) throw new Error('Choose a simpler icon.')
        setRasterIcon(data)
      } finally {
        bitmap.close()
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load icon.')
    } finally {
      setIconLoading(false)
    }
  }
  const chosenIcon = icon.startsWith('custom')
    ? 'custom:' + customIcon
    : icon === 'image' || icon.startsWith('png:')
      ? rasterIcon
      : icon
  function submit(e: React.FormEvent) {
    e.preventDefault()
    try {
      if (url || initial?.source !== 'kubernetes') {
        const parsed = new URL(url)
        if (
          !['http:', 'https:'].includes(parsed.protocol) ||
          parsed.username ||
          parsed.password
        )
          throw new Error()
      }
    } catch {
      setError(
        'Enter a valid HTTP or HTTPS address without embedded credentials.',
      )
      return
    }
    if (!name.trim()) {
      setError('Enter a display name.')
      return
    }
    if (!chosenIcon || iconLoading) {
      setError('Choose an icon first.')
      return
    }
    save({
      id: initial?.id || crypto.randomUUID(),
      name: name.trim(),
      url,
      category,
      description: description.trim(),
      icon: chosenIcon,
      favorite: initial?.favorite || false,
      pinned: initial?.pinned || false,
      hidden: initial?.hidden || false,
      order: initial?.order || 0,
      source: initial?.source || 'manual',
      hostname,
      health_target: healthTarget,
      endpoint_type: url
        ? endpointKind === 'api'
          ? 'api'
          : 'browser'
        : 'internal',
      tags: tags
        .split(',')
        .map((tag) => tag.trim())
        .filter(Boolean),
    })
  }
  return (
    <div
      className="service-overlay"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) close()
      }}
    >
      <dialog
        ref={dialog}
        className="service-dialog"
        aria-labelledby="service-dialog-title"
        onCancel={close}
      >
        <div className="bar justify-between">
          <h2 id="service-dialog-title">
            {initial ? 'Edit service' : 'Add a service'}
          </h2>
          <button aria-label="Close" onClick={close}>
            <X size={18} />
          </button>
        </div>
        <form onSubmit={submit} className="service-form" aria-busy={busy}>
          <label>
            Display name
            <input
              required
              maxLength={120}
              ref={nameInput}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Home storage"
            />
          </label>
          <label>
            Browser address
            <input
              required={initial?.source !== 'kubernetes'}
              maxLength={2048}
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://storage.home.arpa"
            />
          </label>
          <label>
            Endpoint type
            <select
              value={endpointKind}
              onChange={(e) =>
                setEndpointKind(e.target.value as Service['endpoint_type'])
              }
            >
              <option value="browser">Browser portal</option>
              <option value="api">API endpoint</option>
              {!url && <option value="internal">Internal service</option>}
            </select>
          </label>
          <label>
            Category
            <input
              list="service-categories"
              required
              maxLength={64}
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            />
            <datalist id="service-categories">
              {[
                'Applications',
                'Network',
                'Storage',
                'Infrastructure',
                'Media',
                'Kubernetes',
                'Other',
              ].map((v) => (
                <option key={v} value={v} />
              ))}
            </datalist>
          </label>
          <label>
            Icon
            <select
              aria-label="Icon"
              value={
                icon.startsWith('custom:')
                  ? 'custom'
                  : icon.startsWith('png:')
                    ? 'image'
                    : icon
              }
              onChange={(e) => setIcon(e.target.value)}
            >
              <option value="auto">Automatic</option>
              <ServiceIconOptions />
              <option value="custom">Custom initials</option>
              <option value="image">Upload image</option>
            </select>
          </label>
          {icon.startsWith('custom') && (
            <label>
              Custom initials
              <input
                required
                maxLength={4}
                pattern="[A-Za-z0-9]{1,4}"
                value={customIcon}
                onChange={(e) => setCustomIcon(e.target.value)}
              />
            </label>
          )}
          {(icon === 'image' || icon.startsWith('png:')) && (
            <label>
              Icon image
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp"
                onChange={(event) => void uploadIcon(event.target.files?.[0])}
              />
              <small>PNG, JPEG or WebP, up to 1 MB.</small>
            </label>
          )}
          <span className="service-icon">
            <ServiceIcon icon={chosenIcon} name={name} />
          </span>
          <label>
            Description <span className="muted">(optional)</span>
            <input
              maxLength={240}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="A short note"
            />
          </label>
          <label>
            Hostname or IP (optional)
            <input
              maxLength={253}
              value={hostname}
              onChange={(e) => setHostname(e.target.value)}
            />
          </label>
          <label>
            Configured health evidence
            <select
              value={healthTarget}
              onChange={(e) => setHealthTarget(e.target.value)}
            >
              <option value="">None</option>
              {Object.keys(health).map((target) => (
                <option key={target}>{target}</option>
              ))}
            </select>
          </label>
          <label>
            Tags (comma separated)
            <input value={tags} onChange={(e) => setTags(e.target.value)} />
          </label>
          {(error || problem) && (
            <p role="alert" className="service-error">
              {error || problem}
            </p>
          )}
          <div className="bar justify-end">
            <button type="button" onClick={close}>
              Cancel
            </button>
            <button
              className="primary"
              type="submit"
              disabled={busy || iconLoading}
            >
              <Check size={16} />
              Save service
            </button>
          </div>
        </form>
      </dialog>
    </div>
  )
}

export function DashboardPage() {
  const client = useQueryClient()
  const [includeInternal, setIncludeInternal] = useState(false)
  const data = useQuery(includeInternal ? internalServicesQuery : defaultServicesQuery)
  const health = useQuery(read(HealthSchema, path + '/health'))
  const services = useMemo(() => data.data || [], [data.data])
  const [legacy, setLegacy] = useState(legacyServices)
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const [dragging, setDragging] = useState<string | null>(null)
  const [showHidden, setShowHidden] = useState(false)
  const [favorites, setFavorites] = useState(false)
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('All services')
  const [editing, setEditing] = useState<Service | null>(null)
  const [adding, setAdding] = useState(false)
  const [toast, setToast] = useState('')
  const categories = useMemo(
    () => ['All services', ...new Set(services.map((s) => s.category))],
    [services],
  )
  const visible = services.filter(
    (s) =>
      (showHidden || !s.hidden) &&
      (includeInternal || Boolean(s.url) || s.source === 'manual') &&
      (!favorites || s.favorite) &&
      (category === 'All services' || s.category === category) &&
      `${s.name} ${s.category} ${s.description} ${s.url} ${s.hostname} ${s.tags?.join(' ')}`
        .toLowerCase()
        .includes(query.toLowerCase()),
  )
  async function mutate(action: () => Promise<unknown>, message: string) {
    if (busy) return
    setBusy(true)
    setProblem('')
    try {
      await action()
      await data.refetch({ throwOnError: true })
      setToast(message)
      setAdding(false)
      setEditing(null)
    } catch (error) {
      setProblem(
        error instanceof Error ? error.message : 'Unable to save service',
      )
    } finally {
      setBusy(false)
    }
  }
  function save(service: Service) {
    void mutate(
      () => apiRequest(path, { method: 'PUT', body: JSON.stringify(service) }),
      'Service saved',
    )
  }
  function update(service: Service) {
    save(service)
  }
  function remove(service: Service) {
    if (service.source === 'kubernetes') {
      update({ ...service, hidden: true })
    } else if (confirm(`Remove ${service.name} from the dashboard?`)) {
      void mutate(
        () => apiRequest(path + '/' + service.id, { method: 'DELETE' }),
        'Service removed',
      )
    }
  }
  function move(service: Service, target: Service) {
    if (!target || service.id === target.id || service.pinned !== target.pinned)
      return
    const list = [...services]
    list.splice(list.indexOf(service), 1)
    list.splice(services.indexOf(target), 0, service)
    void mutate(async () => {
      for (const [order, item] of list.entries()) {
        if (item.order !== order)
          await apiRequest(path, {
            method: 'PUT',
            body: JSON.stringify({ ...item, order }),
          })
      }
    }, 'Order saved')
  }
  function importLegacy() {
    void mutate(async () => {
      for (const service of legacy) {
        if (!services.some((item) => item.id === service.id)) {
          await apiRequest(path, {
            method: 'PUT',
            body: JSON.stringify(service),
          })
        }
      }
      localStorage.removeItem(legacyKey)
      setLegacy([])
    }, 'Browser bookmarks imported')
  }
  async function refresh() {
    await client.invalidateQueries()
  }
  return (
    <div className="ops dashboard-home">
      <div className="dashboard-heading">
        <div>
          <h1>Dashboard</h1>
        </div>
        <div className="bar">
          <button
            title="Refresh dashboard"
            disabled={data.isFetching || busy}
            onClick={() => void refresh()}
          >
            <RefreshCw size={16} /> Refresh
          </button>
          <button
            disabled={busy || data.isError || data.isPending}
            className="primary"
            onClick={() => {
              setProblem('')
              setAdding(true)
            }}
          >
            <Plus size={17} /> Add service
          </button>
        </div>
      </div>
      <Panel
        title="Infrastructure at a glance"
        refreshControl={false}
        schema={Summary}
        path="/inventory/summary"
      >
        {(s) => (
          <>
            <div className="home-metrics">
              <Link to="/assets?view=all&identity=verified">
                <span>
                  <Box size={17} />
                  Verified assets
                </span>
                <strong>{s.total}</strong>
              </Link>
              <Link to="/assets?view=all&identity=verified&status=online">
                <span>
                  <Activity size={17} />
                  Online
                </span>
                <strong>{s.by_status.online ?? 0}</strong>
              </Link>
              <Link to="/discovery">
                <span>
                  <Wifi size={17} />
                  Discovered
                </span>
                <strong>{s.discovered}</strong>
              </Link>
              <Link to="/network-discovery">
                <span><Wifi size={17} /> Network devices</span>
                <strong>{s.network_devices}</strong>
              </Link>
              <Link to="/network-discovery?new=true">
                <span><Activity size={17} /> Reachable · new</span>
                <strong>{s.network_reachable} · {s.network_new}</strong>
                <small>Last scan {s.network_last_scan ? new Date(s.network_last_scan).toLocaleString() : 'never'}</small>
              </Link>
              <Link to="/discovery">
                <span>
                  <Cloud size={17} />
                  Providers
                </span>
                <strong>
                  {s.enabled}
                  <small> / {s.registered} active</small>
                </strong>
              </Link>
            </div>
            <details>
              <summary>Verified asset types</summary>
              <div className="composition">
                {Object.entries(s.by_type).map(([kind, count]) => (
                  <Link
                    key={kind}
                    to={'/assets?identity=verified&asset_type=' + kind}
                  >
                    {kind}
                    <strong>{count}</strong>
                  </Link>
                ))}
              </div>
            </details>
            <p className="muted">
              Asset totals include historical identities. Kubernetes readiness
              is assessed separately.
            </p>
            {s.kubernetes && (
              <>
                <h2>Kubernetes health · latest snapshots</h2>
                <div className="snapshot-grid">
                  {Object.entries(s.kubernetes).map(([kind, values]) => (
                    <div key={kind}>
                      <h3>{kind}</h3>
                      <Distribution
                        values={values}
                        path={
                          ['clusters', 'nodes'].includes(kind)
                            ? '/compute'
                            : '/' + kind
                        }
                        filter={
                          kind === 'clusters' ? 'cluster_status' : 'status'
                        }
                      />
                    </div>
                  ))}
                </div>
              </>
            )}
          </>
        )}
      </Panel>
      <section className="launchpad" aria-busy={data.isFetching || busy}>
        {(problem || data.isError) && (
          <p role="alert">{problem || 'Unable to load services'}</p>
        )}
        {legacy.length > 0 && (
          <button disabled={busy || !data.isSuccess} onClick={importLegacy}>
            Import {legacy.length} browser bookmarks
          </button>
        )}
        <div className="launchpad-head">
          <div>
            <h2>Service launchpad</h2>
          </div>
          <div className="service-tools">
            <label className="service-search">
              <Search size={16} />
              <input
                aria-label="Search services"
                placeholder="Search services"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              {query && (
                <button aria-label="Clear search" onClick={() => setQuery('')}>
                  <X size={14} />
                </button>
              )}
            </label>
          </div>
        </div>
        <div className="bar">
          <button
            aria-pressed={favorites}
            onClick={() => setFavorites(!favorites)}
          >
            Favorites
          </button>
          <button
            aria-pressed={showHidden}
            onClick={() => setShowHidden(!showHidden)}
          >
            Show hidden
          </button>
          <label className="internal-filter">
            <input
              type="checkbox"
              checked={includeInternal}
              onChange={(event) => setIncludeInternal(event.target.checked)}
            />
            Include internal services
          </label>
        </div>
        {services.length > 0 && (
          <div className="service-filters" aria-label="Service categories">
            {categories.map((c) => (
              <button
                key={c}
                aria-pressed={category === c}
                className={category === c ? 'selected' : ''}
                onClick={() => setCategory(c)}
              >
                {c}
              </button>
            ))}
          </div>
        )}
        {data.isPending ? (
          <p role="status">Loading services…</p>
        ) : visible.length ? (
          <div className="service-grid">
            {visible.map((service) => {
              const sample = health.data?.[service.health_target || '']
              return (
                <article
                  className="service-card"
                  key={service.id}
                  draggable={!busy}
                  onDragStart={() => setDragging(service.id)}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault()
                    const item = services.find((s) => s.id === dragging)
                    if (item) move(item, service)
                    setDragging(null)
                  }}
                >
                  <a
                    className="service-launch"
                    href={service.url || undefined}
                    target="_blank"
                    rel="noopener noreferrer"
                    aria-label={
                      service.url
                        ? `Open ${service.name} in a new tab`
                        : service.name
                    }
                  >
                    <span className="service-icon">
                      <ServiceIcon icon={service.icon} name={service.name} />
                    </span>
                    <span className="service-title">
                      {service.name}
                      {service.url && <ArrowUpRight size={15} />}
                    </span>
                    <small>
                      {service.category} ·{' '}
                      {service.endpoint_type === 'api' ? 'API · ' : ''}{' '}
                      {service.source === 'manual'
                        ? 'Unverified'
                        : service.url
                          ? 'Inferred'
                          : 'Internal'}
                    </small>
                    {sample && (
                      <p>
                        {sample.available
                          ? 'Monitor available'
                          : 'Monitor unavailable'}{' '}
                        · {new Date(sample.checked_at).toLocaleString()}
                      </p>
                    )}
                    {service.description && <p>{service.description}</p>}
                  </a>
                  <div className="service-actions">
                    <button
                      disabled={busy}
                      title={service.pinned ? 'Unpin service' : 'Pin service'}
                      aria-label={
                        service.pinned
                          ? `Unpin ${service.name}`
                          : `Pin ${service.name}`
                      }
                      aria-pressed={service.pinned}
                      onClick={() =>
                        update({ ...service, pinned: !service.pinned })
                      }
                    >
                      <Pin
                        size={16}
                        fill={service.pinned ? 'currentColor' : 'none'}
                      />
                    </button>
                    <button
                      disabled={busy}
                      title={
                        service.favorite ? 'Remove favorite' : 'Add favorite'
                      }
                      aria-label={
                        service.favorite
                          ? `Unfavorite ${service.name}`
                          : `Favorite ${service.name}`
                      }
                      aria-pressed={service.favorite}
                      onClick={() =>
                        update({ ...service, favorite: !service.favorite })
                      }
                    >
                      <Heart
                        size={16}
                        fill={service.favorite ? 'currentColor' : 'none'}
                      />
                    </button>
                    <ServiceMenu
                      name={service.name}
                      disabled={busy}
                      actions={[
                        {
                          label: `Edit ${service.name}`,
                          run: () => {
                            setProblem('')
                            setEditing(service)
                          },
                        },
                        ...(service.url ? [{
                          label: `${service.hidden ? 'Show' : 'Hide'} ${service.name}`,
                          run: () =>
                            update({ ...service, hidden: !service.hidden }),
                        }] : []),
                        {
                          label: `Move ${service.name} earlier`,
                          disabled:
                            visible[visible.indexOf(service) - 1]?.pinned !==
                            service.pinned,
                          run: () =>
                            move(
                              service,
                              visible[visible.indexOf(service) - 1],
                            ),
                        },
                        {
                          label: `Move ${service.name} later`,
                          disabled:
                            visible[visible.indexOf(service) + 1]?.pinned !==
                            service.pinned,
                          run: () =>
                            move(
                              service,
                              visible[visible.indexOf(service) + 1],
                            ),
                        },
                        {
                          label: `Remove ${service.name}`,
                          destructive: true,
                          run: () => remove(service),
                        },
                      ]}
                    />
                  </div>
                </article>
              )
            })}
          </div>
        ) : (
          <div className="launchpad-empty">
            <span className="empty-icon">
              <Server size={23} />
            </span>
            <h3>
              {services.length
                ? 'No matching services'
                : 'Make this dashboard yours'}
            </h3>
            <p>
              {services.length
                ? 'Try another search or category.'
                : 'Add a browser link to an application, firewall, NAS, printer or any device you use.'}
            </p>
            {!services.length && (
              <button
                disabled={busy || data.isError || data.isPending}
                className="primary"
                onClick={() => {
                  setProblem('')
                  setAdding(true)
                }}
              >
                <Plus size={16} /> Add your first service
              </button>
            )}
          </div>
        )}
        <div className="launchpad-foot">
          <span>
            Availability uses configured monitor evidence; links are never
            probed automatically.
          </span>
          <span>
            {data.dataUpdatedAt
              ? new Date(data.dataUpdatedAt).toLocaleString()
              : 'Not refreshed'}
          </span>
        </div>
      </section>

      <div className="dashboard-lower">
        <section className="quick-links">
          <h2>Explore RogueSpyder</h2>
          <div>
            <Link to="/assets?view=all">
              Inventory <ArrowUpRight size={15} />
            </Link>
            <Link to="/discovery">
              Discovery <ArrowUpRight size={15} />
            </Link>
            <Link to="/history">
              Recent activity <ArrowUpRight size={15} />
            </Link>
            <Link to="/assistant">
              AI Assistant <ArrowUpRight size={15} />
            </Link>
          </div>
        </section>
      </div>
      <Panel
        title="Recent executions"
        refreshControl={false}
        path="/discovery/runs?limit=5"
        schema={Run.array()}
      >
        {(rows) =>
          rows.length ? (
            <Results rows={rows} />
          ) : (
            <Empty>No completed executions yet.</Empty>
          )
        }
      </Panel>
      {(adding || editing) && (
        <ServiceDialog
          busy={busy}
          problem={problem}
          health={health.data || {}}
          initial={editing || undefined}
          close={() => {
            setAdding(false)
            setEditing(null)
          }}
          save={save}
        />
      )}
      {toast && (
        <div role="status" className="service-toast">
          {toast}
          <button
            aria-label="Dismiss notification"
            onClick={() => setToast('')}
          >
            <X size={15} />
          </button>
        </div>
      )}
    </div>
  )
}
