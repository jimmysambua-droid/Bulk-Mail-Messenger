// Development launcher.
//   node scripts/dev.mjs                 web app: Vite + Python backend
//   node scripts/dev.mjs --electron      desktop app: Vite + Electron (Electron starts the backend)
//   node scripts/dev.mjs --backend-only  Python backend on its own
//   add --demo to use the local simulator instead of Microsoft and Google
import { spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { existsSync } from 'node:fs'
import { createRequire } from 'node:module'
import path from 'node:path'
import { requirePython, root } from './lib.mjs'

const args = new Set(process.argv.slice(2))
const python = requirePython()
const envFile = path.join(root, '.env')
if (existsSync(envFile)) process.loadEnvFile(envFile)

const backendPort = process.env.BMM_PORT || '8765'
const webPort = process.env.BMM_WEB_PORT || '5173'
const webUrl = `http://127.0.0.1:${webPort}`
const env = {
  ...process.env,
  BMM_PORT: backendPort,
  BMM_WEB_PORT: webPort,
  // A fresh token per run. Vite's proxy (or Electron) adds it to API calls, so page code never sees it.
  BMM_API_TOKEN: process.env.BMM_API_TOKEN || randomBytes(32).toString('hex'),
  BMM_ALLOWED_ORIGINS: `${webUrl},http://localhost:${webPort}`,
  PYTHONUNBUFFERED: '1',
  BMM_WATCH_STDIN: '1',
}

const children = []
let stopping = false

function start(name, command, commandArgs, options = {}) {
  const child = spawn(command, commandArgs, {
    cwd: root,
    env,
    stdio: ['pipe', 'inherit', 'inherit'],
    ...options,
  })
  child.on('error', (error) => {
    console.error(`[${name}] ${error.message}`)
    stop(1)
  })
  child.on('exit', (code) => {
    if (!stopping) {
      console.log(`[${name}] exited (${code ?? 'signal'})`)
      stop(code ?? 0)
    }
  })
  children.push({ name, child })
  return child
}

function stop(code = 0) {
  if (stopping) return
  stopping = true
  for (const { name, child } of children) {
    // Python processes shut down cleanly when their stdin closes.
    child.stdin?.end()
    if (name === 'vite' || name === 'electron') child.kill()
  }
  setTimeout(() => {
    for (const { child } of children) if (child.exitCode === null) child.kill()
    process.exit(code)
  }, 2500)
}
process.on('SIGINT', () => stop(0))
process.on('SIGTERM', () => stop(0))

async function waitFor(url, name) {
  for (let i = 0; i < 150 && !stopping; i++) {
    try {
      const response = await fetch(url)
      if (response.ok) return
    } catch {
      // not up yet
    }
    await new Promise((resolve) => setTimeout(resolve, 200))
  }
  if (!stopping) {
    console.error(`${name} did not start`)
    stop(1)
  }
}

if (args.has('--demo')) {
  const simulatorPort = process.env.BMM_SIMULATOR_PORT || '8799'
  const simulator = `http://127.0.0.1:${simulatorPort}`
  Object.assign(env, {
    BMM_SIMULATOR_PORT: simulatorPort,
    BMM_DATA_DIR: process.env.BMM_DEMO_DATA_DIR || path.join(root, '.data', 'demo'),
    BMM_KEYRING_SERVICE: 'BulkMailMessenger-demo',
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
  })
  start('simulator', python, [path.join('tests', 'simulator', 'server.py')])
  await waitFor(`${simulator}/sim/health`, 'Simulator')
}

const electronMode = args.has('--electron')
if (!electronMode) {
  start('backend', python, [path.join('backend', 'run.py')])
  await waitFor(`http://127.0.0.1:${backendPort}/api/health`, 'Backend')
}

if (!args.has('--backend-only')) {
  const require = createRequire(path.join(root, 'frontend', 'package.json'))
  const vite = path.join(path.dirname(require.resolve('vite/package.json')), 'bin', 'vite.js')
  start('vite', process.execPath, [vite, '--port', webPort, '--strictPort'], { cwd: path.join(root, 'frontend') })
  await waitFor(webUrl, 'Vite')
}

if (electronMode && !stopping) {
  const electron = createRequire(import.meta.url)('electron')
  start('electron', electron, ['.'], { env: { ...env, BMM_DEV_URL: webUrl } })
}
