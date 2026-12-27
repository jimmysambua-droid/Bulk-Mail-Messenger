// Runs the Python backend as a child process.
const { spawn } = require('node:child_process')
const { createWriteStream, existsSync, mkdirSync, renameSync, statSync } = require('node:fs')
const path = require('node:path')

const ALREADY_RUNNING = 3
const MAX_LOG_SIZE = 2 * 1024 * 1024
const START_TIMEOUT = 60_000
const STOP_TIMEOUT = 8_000

class Backend {
  /**
   * @param {{ command: string, args: string[], env: NodeJS.ProcessEnv, url: string, logFile: string | null, onCrash: () => void }} options
   */
  constructor(options) {
    this.options = options
    this.child = null
    this.starting = null
  }

  /** Starts the backend and resolves once it answers. Calling it again while it runs does nothing. */
  start() {
    this.starting ??= this.#start().finally(() => (this.starting = null))
    return this.starting
  }

  async #start() {
    if (this.child) return
    const { command, args, env, logFile } = this.options
    if (!existsSync(command)) throw new Error(`The mail service is missing: ${command}`)

    const child = spawn(command, args, {
      // The backend watches stdin and shuts down cleanly when it closes, even if this app is killed.
      env: { ...env, BMM_WATCH_STDIN: '1', PYTHONUNBUFFERED: '1', PYTHONUTF8: '1' },
      stdio: ['pipe', logFile ? 'pipe' : 'inherit', logFile ? 'pipe' : 'inherit'],
      windowsHide: true,
    })
    this.child = child
    child.stdin.on('error', () => {})
    if (logFile) {
      const log = openLog(logFile)
      child.stdout.pipe(log, { end: false })
      child.stderr.pipe(log, { end: false })
      child.once('close', () => log.end())
    }

    let ready = false
    const exited = new Promise((_, reject) => {
      child.once('error', (error) => {
        if (this.child === child) this.child = null
        reject(error)
      })
      child.once('exit', (code) => {
        const expected = this.child !== child
        if (!expected) this.child = null
        reject(Object.assign(new Error('The mail service stopped while starting.'), { alreadyRunning: code === ALREADY_RUNNING }))
        if (ready && !expected) this.options.onCrash()
      })
    })
    exited.catch(() => {})

    try {
      await Promise.race([this.#answers(child), exited])
      ready = true
    } catch (error) {
      await this.stop()
      throw error
    }
  }

  async #answers(child) {
    const deadline = Date.now() + START_TIMEOUT
    while (this.child === child) {
      try {
        const response = await fetch(`${this.options.url}/api/health`, { signal: AbortSignal.timeout(2000) })
        if (response.ok) return
      } catch {
        // Not up yet.
      }
      if (Date.now() > deadline) throw new Error('The mail service took too long to start.')
      await new Promise((resolve) => setTimeout(resolve, 150))
    }
  }

  /** Closes the backend, letting an email that is being handed over finish first. */
  async stop() {
    const child = this.child
    if (!child) return
    this.child = null
    if (child.exitCode !== null || child.signalCode !== null) return
    await new Promise((resolve) => {
      const timer = setTimeout(() => child.kill(), STOP_TIMEOUT)
      child.once('exit', () => {
        clearTimeout(timer)
        resolve()
      })
      child.stdin.end()
    })
  }
}

function openLog(file) {
  mkdirSync(path.dirname(file), { recursive: true })
  if (existsSync(file) && statSync(file).size > MAX_LOG_SIZE) renameSync(file, `${file}.old`)
  return createWriteStream(file, { flags: 'a' })
}

module.exports = { Backend }
