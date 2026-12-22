import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiRequest } from '../../lib/api/client'
import { Refresh } from './Refresh'

type Network = { id: string; name: string; cidr: string; description?: string; enabled: boolean; interval_seconds: number }
type Device = { id: string; ip: string; hostname?: string; mac?: string; first_seen: string; last_seen: string; reachable: boolean; stale: boolean; reachability: string; new: boolean; acknowledged: boolean }

export function NetworkDiscovery() {
  const client = useQueryClient()
  const [name, setName] = useState('')
  const [cidr, setCidr] = useState('')
  const [search, setSearch] = useState('')
  const [onlyNew, setOnlyNew] = useState(() => new URLSearchParams(window.location.search).get('new') === 'true')
  const networks = useQuery({ queryKey: ['network-discovery', 'networks'], queryFn: () => apiRequest<Network[]>('/network-discovery/networks') })
  const devices = useQuery({ queryKey: ['network-discovery', 'devices', onlyNew, search], queryFn: () => apiRequest<Device[]>(`/network-discovery/devices?new=${onlyNew}&search=${encodeURIComponent(search)}`), refetchInterval: 5000 })
  const scans = useQuery({ queryKey: ['network-discovery', 'scans'], queryFn: () => apiRequest<{id:string;status:string;results:number;duration_seconds?:number;error?:string}[]>('/network-discovery/scans'), refetchInterval: 5000 })
  const refresh = () => client.invalidateQueries({ queryKey: ['network-discovery'] })
  const create = useMutation({ mutationFn: () => apiRequest<Network>('/network-discovery/networks', { method: 'POST', body: JSON.stringify({ name, cidr, enabled: false }) }), onSuccess: () => { setName(''); setCidr(''); refresh() } })
  const update = useMutation({ mutationFn: (network: Network) => apiRequest<Network>(`/network-discovery/networks/${network.id}`, { method: 'PUT', body: JSON.stringify({ name: network.name, cidr: network.cidr, description: network.description, enabled: !network.enabled, interval_seconds: network.interval_seconds }) }), onSuccess: refresh })
  const save = useMutation({ mutationFn: (network: Network) => apiRequest<Network>(`/network-discovery/networks/${network.id}`, { method: 'PUT', body: JSON.stringify({ name: network.name, cidr: network.cidr, description: network.description, enabled: network.enabled, interval_seconds: network.interval_seconds }) }), onSuccess: refresh })
  const remove = useMutation({ mutationFn: (id: string) => apiRequest(`/network-discovery/networks/${id}`, { method: 'DELETE' }), onSuccess: refresh })
  const scan = useMutation({ mutationFn: (id: string) => apiRequest(`/network-discovery/networks/${id}/scan`, { method: 'POST', timeoutMs: 25000 }), onSuccess: refresh })
  const ack = useMutation({ mutationFn: (id: string) => apiRequest(`/network-discovery/devices/acknowledge/${encodeURIComponent(id)}`, { method: 'POST' }), onSuccess: refresh })
  const ackAll = useMutation({ mutationFn: () => apiRequest('/network-discovery/devices/acknowledge-all', { method: 'POST' }), onSuccess: refresh })
  return <Refresh title="Network Discovery" description="Review explicitly configured private networks and devices observed in the local neighbor cache.">
    <section className="panel p-4"><h2 className="font-semibold">Configured networks</h2>
      {networks.isLoading ? <p>Loading networks…</p> : networks.isError ? <p role="alert">Unable to load network configuration.</p> : networks.data?.length ? networks.data.map((n) => <div className="bar my-2" key={n.id}><strong>{n.name}</strong><span>{n.cidr}</span><span>{n.enabled ? 'Enabled' : 'Disabled'} · every {Math.round(n.interval_seconds / 60)} min</span><button onClick={() => update.mutate(n)}>{n.enabled ? 'Disable' : 'Enable'}</button><button onClick={() => { const nextName = window.prompt('Network name', n.name); if (nextName !== null) { const nextCidr = window.prompt('IPv4 CIDR', n.cidr); if (nextCidr !== null) save.mutate({ ...n, name: nextName, cidr: nextCidr }) } }}>Edit</button><button onClick={() => remove.mutate(n.id)}>Delete</button><button disabled={!n.enabled || scan.isPending} onClick={() => scan.mutate(n.id)}>Scan now</button></div>) : <p>No networks configured. Discovery is disabled until an authorized network is added and enabled.</p>}
      <form className="bar mt-4" onSubmit={(event) => { event.preventDefault(); create.mutate() }}><label>Network name <input required value={name} onChange={(e) => setName(e.target.value)} /></label><label>IPv4 CIDR <input required placeholder="192.168.2.0/24" value={cidr} onChange={(e) => setCidr(e.target.value)} /></label><button className="primary" disabled={create.isPending}>Add network</button></form>
      {(create.isError || update.isError || save.isError || remove.isError || scan.isError) && <p role="alert">Request failed. Check the CIDR and network state, then retry.</p>}
      {scan.isPending && <p role="status">Scanning authorized network…</p>}
    </section>
    <section className="panel mt-4 p-4"><div className="bar"><h2 className="font-semibold">Discovered devices</h2><input aria-label="Search devices" placeholder="Search IP, MAC or hostname" value={search} onChange={(e) => setSearch(e.target.value)} /><label><input type="checkbox" checked={onlyNew} onChange={(e) => setOnlyNew(e.target.checked)} /> New devices</label><button onClick={() => ackAll.mutate()}>Acknowledge all</button></div>
      {devices.isLoading ? <p>Loading devices…</p> : devices.isError ? <p role="alert">Unable to load inventory.</p> : !devices.data?.length ? <p>No matching devices. Initial scan observations form the baseline.</p> : <div className="overflow-x-auto"><table className="w-full text-left"><thead><tr><th>Device</th><th>IP</th><th>MAC</th><th>Reachability</th><th>First Seen</th><th>Last Seen</th><th>New</th><th /></tr></thead><tbody>{devices.data.map((d) => <tr key={d.id}><td>{d.hostname || 'Unknown'}</td><td>{d.ip}</td><td>{d.mac || 'Unknown'}</td><td>{d.stale ? 'Stale' : d.reachability}</td><td>{new Date(d.first_seen).toLocaleString()}</td><td>{new Date(d.last_seen).toLocaleString()}</td><td>{d.new && !d.acknowledged ? 'New' : 'Known'}</td><td>{d.new && <button onClick={() => ack.mutate(d.id)}>Acknowledge</button>}</td></tr>)}</tbody></table></div>}
    </section>
    <section className="panel mt-4 p-4"><h2 className="font-semibold">Recent scans</h2>{scans.isLoading ? <p>Loading scan history…</p> : scans.isError ? <p role="alert">Unable to load scan history.</p> : scans.data?.length ? scans.data.map((s) => <p key={s.id}>{s.status} · {s.results} observations · {s.duration_seconds ?? '—'}s {s.error}</p>) : <p>No scans have run.</p>}</section>
  </Refresh>
}
