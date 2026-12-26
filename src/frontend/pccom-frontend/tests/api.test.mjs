import test from 'node:test'
import assert from 'node:assert/strict'
import { createServer } from 'vite'
import { createServer as httpServer } from 'node:http'

// Only a loopback fixture. Neither the build environment nor an existing .env is used.
const vite = await createServer({
  configFile: false, envFile: false, appType: 'custom',
  define: { 'import.meta.env.VITE_API_BASE_URL': JSON.stringify('') },
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
})
const client = await vite.ssrLoadModule('/src/api.ts')
await vite.close()

test('Tenant and site must both match the role assignment', () => {
  const scope = { tenant_id: 't1', site_id: 'a' }
  const user = { roles: ['ADMIN'], scopes: [{ ...scope, roles: ['CONTENT_AUTHOR'] }] }
  assert.deepEqual(client.rolesAt(user, scope), ['CONTENT_AUTHOR'])
  assert.deepEqual(client.rolesAt(user, { ...scope, tenant_id: 't2' }), [])
  assert.deepEqual(client.rolesAt(user, { ...scope, site_id: 'b' }), [])
  assert.deepEqual(client.rolesAt(user, undefined), [])
})

test('Validation details include both the rule and the failing field', () => {
  const err = detail => ({ isAxiosError: true, response: { status: 422, data: { detail } } })
  assert.equal(client.errorText(err({message:'Chưa hợp lệ',failedChecks:[{message:'Chưa có đích'}]})),
    'HTTP 422 · Chưa hợp lệ · Chưa có đích')
  assert.match(client.errorText(err([{loc:['body','title'],msg:'required'}])), /title: required/)
})

test('Concurrent 401s refresh once, retry the same command and revoke the rotated token', async () => {
  const refreshes = []
  const logouts = []
  const keys = []
  let generation = 0
  let accepted = 1
  let invalid = 0
  const pair = () => ({access_token:'a' + generation, refresh_token:'r' + generation})
  const server = httpServer(async (req, res) => {
    let raw = ''
    for await (const chunk of req) raw += chunk
    const send = (code, body) => {
      res.writeHead(code, { 'content-type': 'application/json' })
      res.end(JSON.stringify(body))
    }
    if (req.url === '/api/v1/auth/login') return send(200, pair())
    if (req.url === '/api/v1/auth/me') return send(200, {user_id:'u',roles:['OPERATOR']})
    if (req.url === '/api/v1/auth/logout') {
      logouts.push(JSON.parse(raw).refresh_token)
      return send(200, {})
    }
    if (req.url === '/api/v1/auth/refresh') {
      const token = JSON.parse(raw).refresh_token
      refreshes.push(token)
      if (token !== pair().refresh_token) return send(401, {})
      ++generation
      return setTimeout(() => send(200, pair()), 30)
    }
    if (req.url === '/command') {
      const key = req.headers['idempotency-key']
      keys.push(key)
      if (req.headers.authorization !== 'Bearer a' + accepted) return send(401, {})
      return send(200, {key})
    }
    send(404, {})
  })
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve))
  const base = 'http://127.0.0.1:' + server.address().port
  let isolated
  try {
    isolated = await createServer({
      configFile: false, envFile: false, appType: 'custom',
      define: { 'import.meta.env.VITE_API_BASE_URL': JSON.stringify(base) },
      server: { middlewareMode: true, hmr: false, ws: false, watch: null },
      optimizeDeps: { noDiscovery: true },
    })
    const app = await isolated.ssrLoadModule('/src/api.ts')
    app.setUnauthorizedHandler(() => ++invalid)
    const command = key => app.api.post('/command', {}, {headers: {'Idempotency-Key': key}})
    await app.login('fixture', 'local-only')
    const rs = await Promise.all([command('one'), command('two')])
    assert.deepEqual(rs.map(r => r.data.key), ['one','two'])
    assert.deepEqual(refreshes, ['r0'])
    accepted = 2
    await command('three')
    assert.deepEqual(refreshes, ['r0','r1'])
    assert.deepEqual(keys.sort(), ['one','one','three','three','two','two'])
    await app.endSession()
    assert.deepEqual(logouts, ['r2'])
    assert.equal(invalid, 0)
  } finally {
    await isolated?.close()
    server.closeAllConnections()
    await new Promise(resolve => server.close(resolve))
  }
})
