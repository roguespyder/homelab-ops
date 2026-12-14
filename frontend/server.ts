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
const reads =
  /^(health|intelligence\/(status|health)|telemetry\/(status|targets|measurements|alerts)|network\/(management|topology|devices(\/[a-f0-9]{64}(\/(observations|names|addresses))?)?)|inventory\/(summary|clusters|nodes|applications|resources|assets(\/[\da-f-]{36}(\/(identifiers|observations))?)?)|discovery\/(providers(\/[\w.%-]+\/[\w.%-]+(\/health)?)?|runs(\/[\da-f-]{36}(\/status)?)?))$/
const displayName = z.strictObject({
  alias: z.string().max(80).nullable(),
  revision: z.int().nonnegative(),
})
const writes =
  /^(inventory\/assets\/[\da-f-]{36}\/display-name|intelligence\/ask|discovery\/runs(\/[\da-f-]{36}\/cancel)?)$/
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
      if (method === 'POST') {
        if (
          headers.origin !== origin ||
          !writes.test(route) ||
          url !== path ||
          headers['content-type'] !== 'application/json'
        )
          return deny()
        let raw = ''
        req.setEncoding('utf8')
        for await (const chunk of req) {
          raw += chunk
          if (raw.length > 2048) return deny(413)
        }
        if (
          route.endsWith('/display-name') ||
          route === 'intelligence/ask' ||
          route === 'discovery/runs'
        ) {
          try {
            const schema = route.endsWith('/display-name')
              ? displayName
              : route === 'intelligence/ask'
                ? question
                : submission
            body = JSON.stringify(schema.parse(JSON.parse(raw)))
          } catch {
            return deny(422)
          }
        } else if (raw) return deny(422)
      } else if (
        method !== 'GET' ||
        !reads.test(route) ||
        /%(?!20)|\.\./i.test(route) ||
        route.split('/').includes('.')
      )
        return deny()
      const result = await fetch(upstream + url, {
        method,
        body,
        redirect: 'error',
        // Allow the backend to return a deterministic fallback after the
        // maximum 60-second inference deadline, before the browser times out.
        signal: AbortSignal.timeout(
          route === 'intelligence/ask'
            ? 68000
            : route.startsWith('telemetry/')
              ? 34000
              : 8000,
        ),
        headers: {
          'Content-Type': 'application/json',
          ...(route === 'health' ? {} : { Authorization: 'Bearer ' + token }),
        },
      })
      if (!result.ok) return deny(result.status)
      const data = JSON.stringify(await result.json())
      if (token && data.includes(JSON.stringify(token).slice(1, -1)))
        return deny(502)
      res.writeHead(result.status, { 'Content-Type': 'application/json' })
      res.end(data)
    } catch {
      deny(502)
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
