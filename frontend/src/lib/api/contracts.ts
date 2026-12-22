import { z } from 'zod'
export const IdentityState = z.enum(['verified', 'provisional', 'ambiguous'])
export const AssetStatus = z.enum([
  'unknown',
  'online',
  'offline',
  'degraded',
  'stale',
])
export const AssetType = z.enum([
  'unknown',
  'physical_host',
  'virtual_machine',
  'hypervisor',
  'compute_node',
  'router',
  'switch',
  'firewall',
  'access_point',
  'storage',
  'container',
  'workload',
  'cluster',
  'service',
  'application',
  'database',
  'network_device',
  'iot_device',
  'camera',
  'printer',
  'endpoint',
])
export const DiscoveryCapability = z.enum([
  'network_interfaces',
  'network_routes',
  'network_neighbors',
  'network_hosts',
  'dns_resolution',
  'service_discovery',
  'hardware_inventory',
  'operating_system',
  'virtual_machines',
  'containers',
  'clusters',
  'compute_nodes',
  'workloads',
  'storage',
  'network_topology',
  'application_endpoints',
  'metrics',
  'availability',
])
export const DiscoveryErrorCode = z.enum([
  'configuration',
  'authorization',
  'authentication',
  'connection',
  'timeout',
  'rate_limit',
  'invalid_response',
  'unavailable',
  'internal',
])
export const DiscoveryMode = z.enum(['passive', 'active', 'api'])
export const DiscoveryRunStatus = z.enum([
  'success',
  'partial',
  'failed',
  'cancelled',
  'skipped',
])
export const IdentifierType = z.enum([
  'configured_instance',
  'ipv4',
  'ipv6',
  'mac_address',
  'interface',
  'network_prefix',
  'hostname',
  'fqdn',
  'serial_number',
  'system_uuid',
  'provider_id',
])
export const ProviderHealthStatus = z.enum([
  'unknown',
  'healthy',
  'degraded',
  'unavailable',
  'misconfigured',
  'disabled',
])
const id = z.guid()
const time = z.string().refine((v) => Number.isFinite(Date.parse(v)))
const count = z.int().nonnegative()
const text = z.string()
export const Summary = z.object({
  kubernetes: z.record(text, z.record(text, count)).optional(),
  discovered: count,
  total: count,
  by_status: z.partialRecord(AssetStatus, count),
  by_type: z.partialRecord(AssetType, count),
  registered: count,
  enabled: count,
  network_devices: count.default(0),
  network_reachable: count.default(0),
  network_new: count.default(0),
  network_last_scan: time.nullable().default(null),
})
export const NameUpdate = z.strictObject({
  alias: text.max(80).nullable(),
  revision: count,
})
export const Identifier = z.object({
  identifier_type: IdentifierType,
  value: text,
  scope: text.nullish(),
})
export const NetworkInterface = z.object({
  name: text,
  scope: text,
  category: text,
  kind: text.nullable(),
  state: text.nullable(),
  mac: text.nullable(),
  addresses: text.array(),
  defaults: count.array(),
  route_observations: id.array().optional(),
  observation: id,
  observed_at: time,
  run: id.nullable(),
})
export const AddressClaim = z.object({
  address: text,
  role: text,
  instance: text,
  asset_id: id.nullable(),
  observation: id,
  observed_at: time,
  historical: z.boolean(),
})
export const Asset = z.object({
  interfaces: NetworkInterface.array().optional(),
  unassociated: Identifier.array().optional(),
  address_context: text.nullish(),
  possible_match: z.boolean().optional(),
  associations: z
    .array(
      z.object({
        key: text,
        scope: text,
        alias: text.nullable(),
        confirmed_address: text.nullable(),
        binding_source: text.nullish(),
        possible: id.array(),
        claims: AddressClaim.array(),
      }),
    )
    .optional(),
  alias_conflict: z.boolean().optional(),
  held_alias: text.nullish(),
  display_name: text.optional(),
  discovered_name: text.optional(),
  alias: text.nullish(),
  revision: count.optional(),
  editable: z.boolean().optional(),
  identity: IdentityState.optional(),
  network_key: text.nullish(),
  local_host: z.boolean().optional(),
  addresses: text.array().optional(),
  address_count: count.optional(),
  hardware: text.nullish(),
  vendor: text.nullish(),
  health: text.nullish(),
  kubernetes: z.boolean().optional(),
  id,
  name: text,
  status: AssetStatus,
  asset_type: AssetType,
  first_seen: time,
  last_seen: time,
  manufacturer: text.nullable(),
  model: text.nullable(),
  operating_system: text.nullable(),
})
export const AssetPage = z.object({
  items: Asset.array().max(100),
  total: count,
})
export const RequestBody = z.object({
  provider_id: text,
  provider_instance_id: text,
})
export type ProviderKey = z.infer<typeof RequestBody>
export const Observation = RequestBody.extend({
  provider_name: text.nullish(),
  id,
  asset_id: id.nullable(),
  discovery_run_id: id.nullable(),
  observed_at: time,
  confidence: z.number().nullable(),
  status: AssetStatus,
  identifiers: Identifier.array(),
  reported_addresses: Identifier.array().optional(),
})
export const Provider = RequestBody.extend({
  description: text.nullish(),
  name: text,
  version: text,
  enabled: z.boolean(),
  agentless: z.boolean(),
  capabilities: DiscoveryCapability.array(),
  discovery_modes: DiscoveryMode.array(),
})
export const Health = z.object({
  status: ProviderHealthStatus,
  checked_at: time.nullish(),
  latency_ms: z.number().min(0).max(3600000).nullish(),
})
export const State = z.object({
  discovery_run_id: id,
  status: z.union([
    DiscoveryRunStatus,
    z.enum(['requested', 'running', 'saving', 'storage_failed', 'cancelling']),
  ]),
})
export const Run = RequestBody.extend({
  provider_name: text.nullish(),
  discovery_run_id: id,
  status: DiscoveryRunStatus,
  started_at: time,
  completed_at: time,
  observation_count: count,
  reconciliation: z
    .object({ reconciled: count, unresolved: count, conflicting: count })
    .nullish(),
  error_count: count,
})
export const Detail = Run.extend({
  errors: z
    .object({
      code: DiscoveryErrorCode,
      retryable: z.boolean(),
      occurred_at: time,
    })
    .array(),
  observation_ids: id.array(),
})
export type Pagination = { limit: number; offset: number }
export type ApiFailure = { detail: string }

export const NetworkPageData = z.object({
  discovered: count,
  total: count,
  items: z.array(
    z.object({
      id: z.string().regex(/^[a-f0-9]{64}$/),
      inventory_id: id.optional(),
      historical: text.array().optional(),
      claims: AddressClaim.array().optional(),
      possible: id.array().optional(),
      confirmed_address: text.nullish(),
      neighbor: z.boolean().optional(),
      interface_category: text.nullish(),
      display_name: text.nullish(),
      scope: text,
      hardware: text.nullable(),
      addresses: z.array(text),
      address_count: count,
      names: z.array(text),
      name_count: count,
      vendor: text.nullable(),
      asset_id: id.nullable(),
      identity: IdentityState,
      states: z.array(text),
      first_seen: time,
      last_seen: time,
      observations: count,
    }),
  ),
})
export const NetworkEvidence = z.object({
  historical: z.boolean().optional(),
  id,
  run: id.nullable(),
  provider: text,
  instance: text,
  observed_at: time,
  confidence: z.number().nullable(),
  states: z.array(text),
  addresses: z.array(text),
})
export const NameEvidence = z.object({
  value: text,
  source: text,
  scope: text.nullable(),
  observed_at: time,
  confidence: z.number().nullable(),
  address: text.nullable(),
  observation: id.nullable(),
})

export const relationshipKinds = [
  'interface',
  'local address',
  'local link',
  'neighbor',
  'membership',
  'subnet',
  'route',
  'non-device',
] as const
export const Relation = z.object({
  scope: text,
  kind: z.enum(relationshipKinds),
  target: text,
  via: text.nullable(),
  table: text.nullable(),
  device: z
    .string()
    .regex(/^[a-f0-9]{64}$/)
    .nullable(),
  identity: IdentityState.nullish(),
  certainty: z.enum(['observed', 'inferred', 'unknown']),
  evidence: z
    .array(
      z.object({
        observation: id,
        route_type: text.nullish(),
        metric: z.number().nullish(),
        run: id.nullable(),
        provider: text,
        instance: text,
        observed_at: time,
        confidence: z.number().nullable(),
      }),
    )
    .min(1),
})
export const Topology = z.object({
  group_count: count.optional(),
  groups: z
    .array(
      z.object({
        id: text,
        instance: text,
        scope: text,
        prefix: text.nullable(),
        count,
      }),
    )
    .optional(),
  total: count,
  relationships: count,
  interfaces: count,
  subnets: count,
  gateways: count,
  devices: count,
  ambiguous: count,
  ipv4: count,
  ipv6: count,
  latest: time.nullable(),
  endpoints: z.record(
    text,
    z
      .object({
        checked_at: time,
        available: z.boolean(),
        latency_ms: count,
        status: count.nullable(),
      })
      .nullable(),
  ),
  items: z.array(Relation).max(100),
})
