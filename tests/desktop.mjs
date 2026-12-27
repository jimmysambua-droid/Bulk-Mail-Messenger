// Drives the packaged desktop app against the local simulator, with Python kept off its PATH.
//   npm run electron:build && npm run test:desktop
import assert from 'node:assert/strict'
import { execFileSync, spawn } from 'node:child_process'
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { requirePython, root } from '../scripts/lib.mjs'

const program = path.join(root, 'release', 'win-unpacked', 'Bulk Mail Messenger.exe')
assert.ok(existsSync(program), 'Run "npm run electron:build" first')

const pick = () => 20000 + Math.floor(Math.random() * 20000)
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
async function until(check, message, timeout = 30_000) {
  const deadline = Date.now() + timeout
  while (Date.now() < deadline) {
    const value = await Promise.resolve().then(check).catch(() => null)
    if (value) return value
    await wait(150)
  }
  throw new Error(`Timed out: ${message}`)
}
const step = (text) => console.log(`ok  ${text}`)

const dataDir = mkdtempSync(path.join(tmpdir(), 'bmm-desktop-'))
const simulatorPort = pick()
const simulator = `http://127.0.0.1:${simulatorPort}`
const env = {
  ...process.env,
  PATH: `${process.env.SystemRoot}\\System32;${process.env.SystemRoot}`,
  BMM_DATA_DIR: dataDir,
  BMM_KEYRING_SERVICE: 'BulkMailMessenger-desktop-test',
  BMM_MICROSOFT_CLIENT_ID: 'demo-client',
  BMM_GOOGLE_CLIENT_ID: 'demo-client',
  BMM_GOOGLE_CLIENT_SECRET: 'demo-secret',
  BMM_MICROSOFT_LOGIN_URL: `${simulator}/ms`,
  BMM_GRAPH_URL: `${simulator}/graph/v1.0`,
  BMM_GOOGLE_AUTH_URL: `${simulator}/google/auth`,
  BMM_GOOGLE_TOKEN_URL: `${simulator}/google/token`,
  BMM_GOOGLE_USERINFO_URL: `${simulator}/google/userinfo`,
  BMM_GOOGLE_SHEETS_URL: `${simulator}/sheets/v4/spreadsheets`,
  BMM_GOOGLE_DRIVE_URL: `${simulator}/drive/v3/files`,
}
delete env.ELECTRON_RUN_AS_NODE

/** The app under test, controlled through Chromium's debugging protocol. */
class DesktopApp {
  static async open() {
    const self = new DesktopApp()
    const port = pick()
    self.process = spawn(program, [`--remote-debugging-port=${port}`], { env, stdio: 'ignore' })
    self.exited = new Promise((resolve) => self.process.once('exit', resolve))
    const target = await until(async () => {
      const targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json()
      return targets.find((item) => item.type === 'page' && item.url.startsWith('http://127.0.0.1'))
    }, 'the window to open', 60_000)
    self.url = new URL(target.url)
    self.socket = new WebSocket(target.webSocketDebuggerUrl)
    self.waiting = new Map()
    self.id = 0
    self.socket.onmessage = ({ data }) => {
      const message = JSON.parse(data)
      self.waiting.get(message.id)?.(message)
    }
    await new Promise((resolve, reject) => {
      self.socket.onopen = resolve
      self.socket.onerror = reject
    })
    return self
  }

  command(method, params = {}) {
    const id = ++this.id
    return new Promise((resolve) => {
      this.waiting.set(id, resolve)
      this.socket.send(JSON.stringify({ id, method, params }))
    })
  }

  async run(expression) {
    const { result } = await this.command('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description ?? 'Page error')
    return result.result.value
  }

  api(url, method = 'GET', body) {
    return this.run(`fetch(${JSON.stringify(url)}, {
      method: '${method}', headers: { 'Content-Type': 'application/json' },
      body: ${body === undefined ? 'undefined' : JSON.stringify(JSON.stringify(body))},
    }).then((response) => response.json())`)
  }

  shows(text) {
    return until(() => this.run(`document.body.innerText.includes(${JSON.stringify(text)})`), `"${text}" on screen`)
  }

  async screenshot(file) {
    const { result } = await this.command('Page.captureScreenshot', { format: 'png' })
    writeFileSync(file, Buffer.from(result.data, 'base64'))
  }

  close() {
    void this.command('Browser.close')
    return Promise.race([this.exited, wait(15_000).then(() => Promise.reject(new Error('The app did not close')))])
  }
}

/** Approves the simulator's sign-in page the way a person's browser would. */
async function approve(authUrl) {
  const page = await (await fetch(authUrl)).text()
  const link = page.match(/id="allow" href="([^"]+)"/)[1].replaceAll('&amp;', '&')
  await fetch(new URL(link, authUrl))
}

/** Process IDs of the packaged backend that listens on a port. */
function backendPid(port) {
  const line = execFileSync('netstat', ['-ano', '-p', 'TCP'], { encoding: 'utf8' })
    .split('\n')
    .find((row) => row.includes(`127.0.0.1:${port} `) && row.includes('LISTENING'))
  return line ? Number(line.trim().split(/\s+/).at(-1)) : null
}

const simulatorProcess = spawn(requirePython(), [path.join('tests', 'simulator', 'server.py')], {
  cwd: root,
  env: { ...process.env, BMM_SIMULATOR_PORT: String(simulatorPort), BMM_WATCH_STDIN: '1' },
  stdio: ['pipe', 'ignore', 'inherit'],
})
let app
try {
  await until(async () => (await fetch(`${simulator}/sim/health`)).ok, 'the simulator')

  app = await DesktopApp.open()
  await app.shows('Connect your Outlook account')
  step('opens without Python on the PATH')

  assert.equal(await app.run('typeof require + typeof process + Object.keys(window.bmm).sort()'),
    'undefinedundefinedisDesktop,onBackendDown,platform,restartBackend')
  const outside = await fetch(new URL('/api/outlook/status', app.url))
  assert.equal(outside.status, 401)
  step('the page has no Node.js access, and other programs cannot use the API')

  await approve((await app.api('/api/outlook/connect', 'POST', { method: 'oauth', email: '' })).auth_url)
  await approve((await app.api('/api/sheets/connect', 'POST')).auth_url)
  await until(async () => (await app.api('/api/outlook/status')).connected, 'Outlook')
  await until(async () => (await app.api('/api/sheets/status')).connected, 'Google')
  await app.run('location.reload()')
  await app.shows('Priya Raman')
  if (process.env.BMM_SCREENSHOT) await app.screenshot(process.env.BMM_SCREENSHOT)
  step('signs in and shows the inbox')

  const source = { spreadsheet_id: 'demo-sheet-1', sheet_id: 0 }
  await app.api('/api/settings', 'PUT', { interval_seconds: 5 })
  const contacts = (await app.api('/api/sheets/preview', 'POST', source)).contacts.filter((c) => c.eligibility === 'eligible')
  const rows = contacts.slice(0, 3).map(({ row, email }) => ({ row, email }))
  const job = await app.api('/api/email/send', 'POST', {
    request_id: 'desktop-test-1', source, subject: 'Hello {{Name}}', html: '<p>Hi {{Name}}</p>', rows, confirmed: true,
  })
  const progress = () => app.api(`/api/email/jobs/${job.id}`)
  await until(async () => (await progress()).sent === 1, 'the first email')

  // The backend dies in the middle of a send.
  process.kill(backendPid(app.url.port))
  await app.shows('The mail service stopped unexpectedly.')
  await app.run(`[...document.querySelectorAll('button')].find((b) => b.textContent === 'Try again').click()`)
  await app.shows('Priya Raman')
  let state = await progress()
  assert.deepEqual([state.status, state.pause_reason, state.sent], ['paused', 'restart', 1])
  step('recovers from a crashed mail service with the send paused')

  // The whole app is killed, so nothing gets the chance to clean up.
  const orphan = backendPid(app.url.port)
  execFileSync('taskkill', ['/F', '/PID', String(app.process.pid)], { stdio: 'ignore' })
  await app.exited
  await until(() => {
    try {
      process.kill(orphan, 0)
      return false
    } catch {
      return true
    }
  }, 'the backend to stop with the app')
  step('leaves no mail service behind when the app is killed')

  app = await DesktopApp.open()
  await app.shows('Priya Raman')
  step('stays signed in after a restart')
  await app.api(`/api/email/jobs/${job.id}/resume`, 'POST')
  await until(async () => (await progress()).status === 'completed' && !(await progress()).sheet_pending, 'the send to finish', 40_000)
  state = await progress()
  const { deliveries, tokens } = await (await fetch(`${simulator}/sim/state`)).json()
  assert.deepEqual(deliveries.map((d) => d.to[0]).sort(), rows.map((r) => r.email).sort())
  assert.ok(state.items.every((item) => item.sheet_state === 'updated'))
  step('finishes the send: each contact emailed exactly once, every status written')

  const files = readdirSync(dataDir, { recursive: true, withFileTypes: true }).filter((f) => f.isFile() && /\.(log|db.*)$/.test(f.name))
  const text = files.map((f) => readFileSync(path.join(f.parentPath, f.name), 'latin1')).join('\n')
  assert.ok(files.length >= 2)
  assert.ok(tokens.length >= 4)
  assert.ok([...tokens, env.BMM_GOOGLE_CLIENT_SECRET].every((secret) => !text.includes(secret)))
  step('no tokens or secrets in the log or database')

  await app.close()
  step('closes cleanly')
} finally {
  app?.process.kill()
  simulatorProcess.stdin.end()
  await wait(1000)
  rmSync(dataDir, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 })
  // The test's own keychain entry.
  const forget = `import contextlib, keyring
with contextlib.suppress(keyring.errors.PasswordDeleteError):
    keyring.delete_password("${env.BMM_KEYRING_SERVICE}", "token-encryption-key")`
  execFileSync(requirePython(), ['-c', forget])
}
