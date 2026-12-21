import { useMemo, useState } from 'react'
import { Activity, ArrowUpRight, Box, Check, Cloud, Cpu, Heart, Plus, RefreshCw, Search, Server, Shield, Wifi, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Panel } from '../operations/Panels'
import { Summary } from '../../lib/api/contracts'

type Service = { id: string; name: string; url: string; category: string; description: string; icon: string; favorite: boolean; pinned: boolean }
const key = 'roguespyder.dashboard.services.v1'
const icons: Record<string, typeof Server> = { server: Server, shield: Shield, wifi: Wifi, cloud: Cloud, cpu: Cpu, box: Box }
function readServices(): Service[] { try { return JSON.parse(localStorage.getItem(key) || '[]') as Service[] } catch { return [] } }

function ServiceDialog({ initial, close, save }: { initial?: Service; close: () => void; save: (service: Service) => void }) {
  const [name, setName] = useState(initial?.name || '')
  const [url, setUrl] = useState(initial?.url || '')
  const [category, setCategory] = useState(initial?.category || 'Applications')
  const [description, setDescription] = useState(initial?.description || '')
  const [icon, setIcon] = useState(initial?.icon || 'server')
  const [error, setError] = useState('')
  function submit(e: React.FormEvent) {
    e.preventDefault()
    try { const parsed = new URL(url); if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password) throw new Error() }
    catch { setError('Enter a valid HTTP or HTTPS address without embedded credentials.'); return }
    if (!name.trim()) { setError('Enter a display name.'); return }
    save({ id: initial?.id || crypto.randomUUID(), name: name.trim(), url, category, description: description.trim(), icon, favorite: initial?.favorite || false, pinned: initial?.pinned || false })
  }
  return <div className="service-overlay" role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget) close() }}><section className="service-dialog" role="dialog" aria-modal="true" aria-labelledby="service-dialog-title"><div className="bar justify-between"><h2 id="service-dialog-title">{initial ? 'Edit service' : 'Add a service'}</h2><button aria-label="Close" onClick={close}><X size={18} /></button></div><form onSubmit={submit} className="service-form"><label>Display name<input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Home storage" /></label><label>Browser address<input type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://storage.home.arpa" /></label><label>Category<select value={category} onChange={(e) => setCategory(e.target.value)}>{['Applications', 'Network', 'Storage', 'Infrastructure', 'Media', 'Other'].map((v) => <option key={v}>{v}</option>)}</select></label><label>Icon<select value={icon} onChange={(e) => setIcon(e.target.value)}>{Object.keys(icons).map((v) => <option key={v} value={v}>{v[0].toUpperCase() + v.slice(1)}</option>)}</select></label><label>Description <span className="muted">(optional)</span><input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="A short note" /></label>{error && <p role="alert" className="service-error">{error}</p>}<div className="bar justify-end"><button type="button" onClick={close}>Cancel</button><button className="primary" type="submit"><Check size={16} />Save service</button></div></form></section></div>
}

export function DashboardPage() {
  const [services, setServices] = useState(readServices)
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('All services')
  const [editing, setEditing] = useState<Service | null>(null)
  const [adding, setAdding] = useState(false)
  const [toast, setToast] = useState('')
  const categories = useMemo(() => ['All services', ...new Set(services.map((s) => s.category))], [services])
  const visible = services.filter((s) => (category === 'All services' || s.category === category) && `${s.name} ${s.category} ${s.description} ${s.url}`.toLowerCase().includes(query.toLowerCase()))
  function persist(next: Service[]) { setServices(next); localStorage.setItem(key, JSON.stringify(next)) }
  function save(service: Service) { persist(services.some((s) => s.id === service.id) ? services.map((s) => s.id === service.id ? service : s) : [...services, service]); setAdding(false); setEditing(null); setToast('Service saved') }
  function update(service: Service) { persist(services.map((s) => s.id === service.id ? service : s)) }
  return <div className="ops dashboard-home">
    <div className="dashboard-heading"><div><span className="eyebrow">ROGUЕSPYDER · HOME</span><h1>Dashboard</h1><p>Your services and infrastructure, at a glance.</p></div><div className="bar"><button title="Refresh infrastructure summary" onClick={() => window.location.reload()}><RefreshCw size={16} /> Refresh</button><button className="primary" onClick={() => setAdding(true)}><Plus size={17} /> Add service</button></div></div>
    <Panel title="Infrastructure at a glance" schema={Summary} path="/inventory/summary">{(s) => <div className="home-metrics"><Link to="/assets?view=all&identity=verified"><span><Box size={17} />Assets</span><strong>{s.total}</strong></Link><Link to="/assets?view=all&identity=verified&status=online"><span><Activity size={17} />Online</span><strong>{s.by_status.online ?? 0}</strong></Link><Link to="/discovery"><span><Wifi size={17} />Discovered</span><strong>{s.discovered}</strong></Link><Link to="/discovery"><span><Cloud size={17} />Providers</span><strong>{s.enabled}<small> / {s.registered} active</small></strong></Link></div>}</Panel>
    <section className="launchpad"><div className="launchpad-head"><div><h2>Service launchpad</h2><p>Open your applications and devices.</p></div><div className="service-tools"><label className="service-search"><Search size={16} /><input aria-label="Search services" placeholder="Search services" value={query} onChange={(e) => setQuery(e.target.value)} />{query && <button aria-label="Clear search" onClick={() => setQuery('')}><X size={14} /></button>}</label></div></div>
      {services.length > 0 && <div className="service-filters" aria-label="Service categories">{categories.map((c) => <button key={c} aria-pressed={category === c} className={category === c ? 'selected' : ''} onClick={() => setCategory(c)}>{c}</button>)}</div>}
      {visible.length ? <div className="service-grid">{visible.map((service) => { const Icon = icons[service.icon] || Server; return <article className="service-card" key={service.id}><a className="service-launch" href={service.url} target="_blank" rel="noopener noreferrer" aria-label={`Open ${service.name} in a new tab`}><span className="service-icon"><Icon size={20} /></span><span className="service-title">{service.name}<ArrowUpRight size={15} /></span><small>{service.category}</small>{service.description && <p>{service.description}</p>}</a><div className="service-actions"><button title={service.pinned ? 'Unpin service' : 'Pin service'} aria-label={service.pinned ? `Unpin ${service.name}` : `Pin ${service.name}`} aria-pressed={service.pinned} onClick={() => update({ ...service, pinned: !service.pinned })}>⌖</button><button title={service.favorite ? 'Remove favorite' : 'Add favorite'} aria-label={service.favorite ? `Unfavorite ${service.name}` : `Favorite ${service.name}`} aria-pressed={service.favorite} onClick={() => update({ ...service, favorite: !service.favorite })}><Heart size={16} fill={service.favorite ? 'currentColor' : 'none'} /></button><button aria-label={`Edit ${service.name}`} onClick={() => setEditing(service)}>Edit</button><button aria-label={`Remove ${service.name}`} onClick={() => { if (confirm(`Remove ${service.name} from the dashboard?`)) { persist(services.filter((s) => s.id !== service.id)); setToast('Service removed') } }}>Remove</button></div></article> })}</div> : <div className="launchpad-empty"><span className="empty-icon"><Server size={23} /></span><h3>{services.length ? 'No matching services' : 'Make this dashboard yours'}</h3><p>{services.length ? 'Try another search or category.' : 'Add a browser link to an application, firewall, NAS, printer or any device you use.'}</p>{!services.length && <button className="primary" onClick={() => setAdding(true)}><Plus size={16} /> Add your first service</button>}</div>}
      <div className="launchpad-foot"><span>Health checks are not configured for manual links.</span><span>Updated just now</span></div>
    </section>
    <div className="dashboard-lower"><section className="quick-links"><h2>Explore RogueSpyder</h2><div><Link to="/assets?view=all">Inventory <ArrowUpRight size={15} /></Link><Link to="/discovery">Discovery <ArrowUpRight size={15} /></Link><Link to="/history">Recent activity <ArrowUpRight size={15} /></Link><Link to="/assistant">AI Assistant <ArrowUpRight size={15} /></Link></div></section><p className="passive-note">Service health reflects configured evidence. Manual bookmarks are not probed automatically.</p></div>
    {(adding || editing) && <ServiceDialog initial={editing || undefined} close={() => { setAdding(false); setEditing(null) }} save={save} />}{toast && <div role="status" className="service-toast">{toast}<button aria-label="Dismiss notification" onClick={() => setToast('')}><X size={15} /></button></div>}
  </div>
}
