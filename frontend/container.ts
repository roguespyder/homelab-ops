import { readFileSync } from 'node:fs'
import { dashboard } from './server.ts'

function secret(name: string) {
  const value = readFileSync('/run/secrets/' + name, 'utf8').trim()
  if (!/^[a-zA-Z0-9_-]{32,128}$/.test(value))
    throw Error('Invalid packaged secret')
  return value
}
const token = secret('api_token')
const password = secret('browser_password')
if (token === password) throw Error('Separate secrets required')
const origin = new URL(process.env.PUBLIC_ORIGIN || 'http://127.0.0.1:8080')
if (
  !['https:', 'http:'].includes(origin.protocol) ||
  origin.username ||
  origin.password ||
  (origin.protocol === 'http:' && origin.hostname !== '127.0.0.1')
)
  throw Error('Invalid origin')
const service = process.env.BACKEND_SERVICE || 'backend'
if (!/^[a-z][a-z0-9-]{0,62}$/.test(service)) throw Error('Invalid service name')
const server = dashboard(8080, 8000, token, {
  origin: origin.origin,
  service,
  password,
})
server.listen(8080, '0.0.0.0')
for (const signal of ['SIGINT', 'SIGTERM'])
  process.once(signal, () => server.close())
