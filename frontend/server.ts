// This is the browser's credential boundary. Only allowlisted requests
// reach the configured backend with the server's operations token.
import { timingSafeEqual } from 'node:crypto'
import { createServer } from 'node:http'
import { readFile } from 'node:fs/promises'
import { z } from 'zod'

const identity = z.string().min(1).max(128)
const submission = z.strictObject({
  provider_id: identity,
  provider_instance_id: identity,
})
// Keep provider selection, limits and any future tool arguments out of the
// browser contract. The backend also applies the configured question limit.
const question = z.strictObject({
  question: z.string().trim().min(1).max(1000),
})
const turn = question.extend({ turn_id: z.uuid().optional() })
const configuration = 'intelligence/configuration'
const providerSettings = z.strictObject({
  provider: z.enum(['deterministic', 'ollama', 'openai']),
  enabled: z.boolean(),
  model: z.string().max(128).regex(/^(?:[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127})?$/),
  endpoint: z.string().max(512).nullable(),
})
const modelDiscovery = z.strictObject({ endpoint: z.string().max(512) })
const decision = z.strictObject({ decision: z.enum(['approve', 'reject']) })
const conversation = /^intelligence\/conversations\/[\da-f-]{36}$/
const messages = /^intelligence\/conversations\/[\da-f-]{36}\/messages$/
const cancelTurn = /^intelligence\/conversations\/[\da-f-]{36}\/messages\/[\da-f-]{36}\/cancel$/
const decideAction = /^intelligence\/conversations\/[\da-f-]{36}\/actions\/[\da-f-]{36}$/
const title = z.strictObject({ title: z.string().trim().min(1).max(80) })
const dashboardRoute = "dashboard/services"
const dashboardItem = /^dashboard\/services\/[\w-]{1,64}$/
const dashboardService = z.strictObject({
  id: z.string().regex(/^[\w-]{1,64}$/), name: z.string().min(1).max(120),
  url: z.string().max(2048), category: z.string().min(1).max(64),
  description: z.string().max(240), icon: z.string().max(4096).regex(/^(auto|server|shield|wifi|cloud|cpu|box|firewall|router|storage|github|proxmox|n8n|ollama|rancher|grafana|prometheus|roguespyder|custom:[A-Za-z0-9]{1,4}|png:[A-Za-z0-9+/]+={0,2})$/),
  favorite: z.boolean(), pinned: z.boolean(), hidden: z.boolean(), order: z.int().nonnegative(),
  source: z.enum(["manual", "kubernetes"]), hostname: z.string().max(253), tags: z.array(z.string().max(64)).max(20), health_target: z.string().max(128).optional(), endpoint_type: z.enum(["browser", "api", "internal"]).optional(),
})
const reads =
  /^(health|integrations|intelligence\/(status|health|configuration|conversations(\/[\da-f-]{36}(\/actions)?)?)|telemetry\/(status|targets|measurements|alerts)|network-discovery\/(networks|devices|scans)|network\/(management|topology|devices(\/[a-f0-9]{64}(\/(observations|names|addresses))?)?)|inventory\/(summary|clusters|nodes|applications|resources|assets(\/[\da-f-]{36}(\/(identifiers|observations))?)?)|discovery\/(providers(\/[\w.%-]+\/[\w.%-]+(\/health)?)?|runs(\/[\da-f-]{36}(\/status)?)?))$/
const displayName = z.strictObject({
  alias: z.string().max(80).nullable(),
  revision: z.int().nonnegative(),
})
const integrationCheck = z.strictObject({
  id: z.string().min(1).max(180).refine((value) =>
    [...value].every((character) => {
      const code = character.codePointAt(0)!
      return code >= 32 && code !== 127
    }),
  ),
})
const networkItem = /^network-discovery\/networks\/[\da-f-]{36}$/
const networkScan = /^network-discovery\/networks\/[\da-f-]{36}\/scan$/
const deviceAck = /^network-discovery\/devices\/acknowledge\/(?:ip|mac)(?::|%3A)[\da-f.:%-]+$/i
const networkInput = z.strictObject({
  name: z.string().min(1).max(80), cidr: z.string().max(32),
  description: z.string().max(240).nullable().optional(),
  enabled: z.boolean().optional(), interval_seconds: z.int().min(300).max(604800).optional(),
})
const writes =
  /^(inventory\/assets\/[\da-f-]{36}\/display-name|intelligence\/ask|discovery\/runs(\/[\da-f-]{36}\/cancel)?|integrations\/check)$/
const host = '127.0.0.1'
const types = {
  js: 'text/javascript',
  css: 'text/css',
  svg: 'image/svg+xml',
  html: 'text/html',
}

/** Serve built assets and same-origin API calls for loopback or packaged evaluation. */
export function dashboard(
  port: number,
  backend: number,
  token?: string,
  packaged?: { origin: string; service: string; password: string },
) {
  const upstream =
    'http://' +
    (packaged?.service ?? host) +
    ':' +
    z.int().min(1).max(65535).parse(backend)
  return createServer(async (req, res) => {
    const origin =
      packaged?.origin ??
      'http://' + host + ':' + (port || req.socket.localPort)
    const deny = (code = 403) => {
      res.writeHead(code)
      res.end()
    }
    res.setHeader('Cache-Control', 'no-store')
    res.setHeader(
      'Content-Security-Policy',
      "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
    )
    res.setHeader('X-Content-Type-Options', 'nosniff')
    const { headers, method, url = '' } = req
    if (packaged && method === 'GET' && url === '/ready') {
      try {
        const result = await fetch(upstream + '/ready', {
          redirect: 'error',
          signal: AbortSignal.timeout(2000),
        })
        return deny(result.ok ? 200 : 503)
      } catch {
        return deny(503)
      }
    }
    if (packaged) {
      const expected = Buffer.from(
        'Basic ' +
          Buffer.from('operator:' + packaged.password).toString('base64'),
      )
      const supplied = Buffer.from(headers.authorization ?? '')
      if (
        expected.length !== supplied.length ||
        !timingSafeEqual(expected, supplied)
      ) {
        res.setHeader('WWW-Authenticate', 'Basic realm="Local evaluation"')
        return deny(401)
      }
    }
    if (
      (!packaged && req.socket.localAddress !== host) ||
      headers.host !== new URL(origin).host ||
      (headers.origin && headers.origin !== origin) ||
      !url.startsWith('/')
    )
      return deny()
    const path = url.split('?')[0]
    try {
      if (!path.startsWith('/api/')) {
        if (method !== 'GET') return deny()
        const file = /^\/(favicon\.svg|assets\/[\w-]+\.(js|css))$/.test(path)
          ? path
          : '/index.html'
        const data = await readFile('dist' + file)
        res.setHeader(
          'Content-Type',
          types[file.split('.').pop() as keyof typeof types],
        )
        res.end(data)
        return
      }
      if (
        !path.startsWith('/api/v1/') ||
        headers['x-ops'] !== '1' ||
        (headers['sec-fetch-site'] &&
          headers['sec-fetch-site'] !== 'same-origin')
      )
        return deny()
      const route = path.slice(8)
      if (
        route.startsWith('telemetry/') &&
        url !== path &&
        (route !== 'telemetry/measurements' ||
          !/^\?metric=[a-z_]{1,48}(&duration=(0|900|3600|21600|86400|604800))?$/.test(
            url.slice(path.length),
          ))
      )
        return deny()
      if (route.startsWith('intelligence/') && url !== path) return deny()
      if (route !== 'health' && !token?.trim()) return deny()
      let body: string | undefined
      if (method === 'POST' || method === 'PATCH' || method === 'DELETE' || method === 'PUT') {
        const dashboardWrite = (method === "PUT" && route === dashboardRoute) || (method === "DELETE" && dashboardItem.test(route))
        const conversationWrite =
          method === 'POST'
            ? route === 'intelligence/conversations' || messages.test(route) ||
              cancelTurn.test(route) || decideAction.test(route)
            : (method === "PATCH" || method === "DELETE") && conversation.test(route)
        const settingsWrite =
          (route === configuration && (method === 'POST' || method === 'DELETE')) ||
          (method === 'POST' && (route === configuration + '/test' || route === configuration + '/models'))
        const networkConfig = (method === 'POST' && route === 'network-discovery/networks') ||
          (method === 'PUT' && networkItem.test(route))
        const networkWrite = networkConfig || (method === 'DELETE' && networkItem.test(route)) ||
          (method === 'POST' && (networkScan.test(route) || deviceAck.test(route) ||
            route === 'network-discovery/devices/acknowledge-all'))
        if (
          headers.origin !== origin ||
          !(networkWrite || dashboardWrite || settingsWrite || conversationWrite || (method === 'POST' && writes.test(route))) ||
          url !== path ||
          (method !== 'DELETE' && headers['content-type'] !== 'application/json')
        )
          return deny()
        let raw = ''
        req.setEncoding('utf8')
        for await (const chunk of req) {
          raw += chunk
          if (raw.length > 8192) return deny(413)
        }
        const schema =
          method === 'DELETE' ? null
          : networkConfig ? networkInput
          : dashboardWrite ? dashboardService
          : method === 'PATCH' || route === 'intelligence/conversations' ? title
          : messages.test(route) ? turn
          : decideAction.test(route) ? decision
          : route === configuration ? providerSettings
          : route === configuration + '/models' ? modelDiscovery
          : route === 'integrations/check' ? integrationCheck
          : route.endsWith('/display-name') ? displayName
          : route === 'intelligence/ask' ? question
          : route === 'discovery/runs' ? submission
          : null
        if (schema) {
          if (raw.length > (messages.test(route) || dashboardWrite ? 8192 : 2048)) return deny(413)
          try {
            body = JSON.stringify(schema.parse(JSON.parse(raw)))
          } catch {
            return deny(422)
          }
        } else if (raw) return deny(422)
      } else if (
        method !== 'GET' ||
        (!reads.test(route) && route !== dashboardRoute && route !== dashboardRoute + "/health") ||
        (route.startsWith(dashboardRoute) && route !== dashboardRoute + '/health' &&
          (route !== dashboardRoute || !['', '?include_internal=true'].includes(url.slice(path.length)))) ||
        /%(?!20)|\.\./i.test(route) ||
        route.split('/').includes('.')
      )
        return deny()
      const disconnect = new AbortController()
      const onClose = () => disconnect.abort()
      res.once('close', onClose)
      const timeout = AbortSignal.timeout(
        route === 'intelligence/ask' || messages.test(route)
          ? 310000
          : networkScan.test(route) || route.startsWith('telemetry/')
            ? 34000
            : 8000,
      )
      let result: globalThis.Response
      try {
        result = await fetch(upstream + url, {
          method,
          body,
          redirect: 'error',
          signal: AbortSignal.any([disconnect.signal, timeout]),
          headers: {
            'Content-Type': 'application/json',
            ...(route === 'health' ? {} : { Authorization: 'Bearer ' + token }),
          },
        })
      } finally {
        res.off('close', onClose)
      }
      if (!result.ok) return deny(result.status)
      if (result.status === 204) { res.writeHead(204); res.end(); return }
      const data = JSON.stringify(await result.json())
      if (token && data.includes(JSON.stringify(token).slice(1, -1)))
        return deny(502)
      res.writeHead(result.status, {
        'Content-Type': 'application/json',
        ...(route.startsWith('intelligence/') ? { 'Cache-Control': 'no-store' } : {}),
      })
      res.end(data)
    } catch {
      if (!res.destroyed) deny(502)
    }
  })
}
if (import.meta.main) {
  const port = z
    .int()
    .min(1)
    .max(65535)
    .parse(Number(process.env.UI_PORT ?? 5173))
  dashboard(
    port,
    Number(process.env.API_PORT ?? 8000),
    process.env.OPS_LOCAL_PROXY === '1' ? process.env.OPS_API_TOKEN : undefined,
  ).listen(port, host, () =>
    console.log('Dashboard http://' + host + ':' + port),
  )
}
