// The desktop shell: one window, one Python backend, and nothing else exposed to the page.
const { randomBytes } = require('node:crypto')
const { mkdirSync } = require('node:fs')
const { createServer } = require('node:net')
const path = require('node:path')
const { app, BrowserWindow, dialog, ipcMain, Menu, session, shell } = require('electron')
const { Backend } = require('./backend')

const root = path.resolve(__dirname, '..')
// Set by scripts/dev.mjs. The page then comes from Vite, whose proxy adds the API token.
const devUrl = app.isPackaged ? null : process.env.BMM_DEV_URL
const token = (devUrl && process.env.BMM_API_TOKEN) || randomBytes(32).toString('hex')
const dataDir = process.env.BMM_DATA_DIR || path.join(app.getPath('appData'), 'BulkMailMessenger')

// Keeping Electron's own files here also makes the single-instance lock apply per data folder.
const electronData = path.join(dataDir, 'electron')
mkdirSync(electronData, { recursive: true })
app.setPath('userData', electronData)
app.setAppUserModelId('com.bulkmailmessenger.app')

/** @type {BrowserWindow | null} */
let window = null
/** @type {Backend | null} */
let backend = null
let apiUrl = ''
let pageUrl = ''
let closeConfirmed = false
let quitting = false

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.on('second-instance', () => {
    if (!window) return
    if (window.isMinimized()) window.restore()
    window.focus()
  })
  app.whenReady().then(launch).catch(fail)
}

app.on('window-all-closed', () => app.quit())
app.on('before-quit', (event) => {
  if (quitting || !backend) return
  // Wait for the backend, so that nothing is cut off half way.
  event.preventDefault()
  quitting = true
  void backend.stop().finally(() => app.quit())
})

async function launch() {
  const port = devUrl ? Number(process.env.BMM_PORT) : await freePort()
  apiUrl = `http://127.0.0.1:${port}`
  pageUrl = devUrl || apiUrl
  const resources = app.isPackaged ? process.resourcesPath : path.join(root, 'build')
  const python = process.platform === 'win32' ? ['Scripts', 'python.exe'] : ['bin', 'python']

  backend = new Backend({
    command: app.isPackaged
      ? path.join(resources, 'backend', process.platform === 'win32' ? 'bmm-backend.exe' : 'bmm-backend')
      : path.join(root, 'backend', '.venv', ...python),
    args: app.isPackaged ? [] : [path.join(root, 'backend', 'run.py')],
    env: {
      ...process.env,
      BMM_HOST: '127.0.0.1',
      BMM_PORT: String(port),
      BMM_API_TOKEN: token,
      BMM_DATA_DIR: dataDir,
      BMM_ALLOWED_ORIGINS: devUrl ? process.env.BMM_ALLOWED_ORIGINS : '',
      BMM_STATIC_DIR: devUrl ? '' : app.isPackaged ? path.join(resources, 'web') : path.join(root, 'frontend', 'dist'),
    },
    url: apiUrl,
    logFile: devUrl ? null : path.join(dataDir, 'logs', 'backend.log'),
    onCrash: () => window?.webContents.send('backend-down'),
  })

  secureSession()
  if (process.platform !== 'darwin') Menu.setApplicationMenu(null)
  if (await startBackend()) createWindow()
}

/** Starts the backend, offering another try when it fails. Returns false when the app is closing instead. */
async function startBackend() {
  for (;;) {
    try {
      await backend.start()
      return true
    } catch (error) {
      if (quitting) return false
      const { response } = await dialog.showMessageBox({
        type: 'error',
        title: 'Bulk Mail Messenger',
        message: error.alreadyRunning ? 'Bulk Mail Messenger is already running' : "The mail service couldn't start",
        detail: error.alreadyRunning
          ? 'The web version is using the same accounts and history. Close it, then try again.'
          : `${error.message}\n\nDetails: ${path.join(dataDir, 'logs', 'backend.log')}`,
        buttons: ['Try again', 'Close'],
        cancelId: 1,
        noLink: true,
      })
      if (response === 1) {
        app.quit()
        return false
      }
    }
  }
}

function secureSession() {
  const { defaultSession } = session
  // The page never sees the token. It is added here, to calls to our own backend only.
  if (!devUrl) {
    defaultSession.webRequest.onBeforeSendHeaders({ urls: [`${apiUrl}/api/*`] }, (details, callback) => {
      callback({ requestHeaders: { ...details.requestHeaders, 'X-BMM-Token': token } })
    })
  }
  const allowed = new Set(['clipboard-sanitized-write'])
  defaultSession.setPermissionRequestHandler((_contents, permission, callback) => callback(allowed.has(permission)))
  defaultSession.setPermissionCheckHandler((_contents, permission) => allowed.has(permission))
}

function createWindow() {
  window = new BrowserWindow({
    width: 1360,
    height: 860,
    minWidth: 720,
    minHeight: 520,
    show: false,
    title: 'Bulk Mail Messenger',
    backgroundColor: '#ffffff',
    icon: path.join(__dirname, 'assets', 'icon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  })
  window.once('ready-to-show', () => window?.show())
  window.on('close', confirmClose)
  window.on('closed', () => (window = null))

  const { webContents } = window
  // Links and sign-in pages open in the person's own browser, never inside the app.
  webContents.setWindowOpenHandler(({ url }) => {
    openExternally(url)
    return { action: 'deny' }
  })
  webContents.on('will-navigate', (event) => {
    if (new URL(event.url).origin === new URL(pageUrl).origin) return
    event.preventDefault()
    openExternally(event.url)
  })
  webContents.on('will-attach-webview', (event) => event.preventDefault())
  webContents.on('context-menu', (_event, params) => showContextMenu(webContents, params))
  void window.loadURL(pageUrl)
}

function openExternally(url) {
  if (/^(https?|mailto):/i.test(url)) void shell.openExternal(url)
}

/** Closing is safe during a send, but it does pause it, so say so first. */
function confirmClose(event) {
  if (closeConfirmed || !window) return
  event.preventDefault()
  const closing = window
  void (async () => {
    if (await isSending()) {
      const { response } = await dialog.showMessageBox(closing, {
        type: 'question',
        title: 'Bulk Mail Messenger',
        message: 'Emails are still being sent',
        detail: 'Closing the app pauses sending. You can resume it the next time you open the app, and nobody is emailed twice.',
        buttons: ['Keep sending', 'Pause and close'],
        defaultId: 0,
        cancelId: 0,
        noLink: true,
      })
      if (response === 0) return
    }
    closeConfirmed = true
    if (!closing.isDestroyed()) closing.close()
  })()
}

async function isSending() {
  try {
    const response = await fetch(`${apiUrl}/api/email/jobs`, {
      headers: { 'X-BMM-Token': token },
      signal: AbortSignal.timeout(2000),
    })
    const { items } = await response.json()
    return items.some((job) => job.status === 'running')
  } catch {
    return false
  }
}

function showContextMenu(webContents, params) {
  const items = []
  if (params.misspelledWord) {
    for (const word of params.dictionarySuggestions.slice(0, 5)) {
      items.push({ label: word, click: () => webContents.replaceMisspelling(word) })
    }
    items.push({ type: 'separator' })
  }
  if (params.isEditable) items.push({ role: 'cut' }, { role: 'copy' }, { role: 'paste' }, { type: 'separator' }, { role: 'selectAll' })
  else if (params.selectionText) items.push({ role: 'copy' })
  if (items.length && window) Menu.buildFromTemplate(items).popup({ window })
}

ipcMain.handle('restart-backend', async (event) => {
  const url = event.senderFrame?.url
  if (!url || new URL(url).origin !== new URL(pageUrl).origin) throw new Error('Not allowed')
  await backend.start()
})

function freePort() {
  return new Promise((resolve, reject) => {
    const server = createServer()
    server.once('error', reject)
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address()
      server.close(() => resolve(port))
    })
  })
}

function fail(error) {
  dialog.showErrorBox("Bulk Mail Messenger couldn't start", String(error?.message ?? error))
  app.quit()
}
