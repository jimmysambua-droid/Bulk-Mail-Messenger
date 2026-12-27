// Packages the Python backend into build/backend, so the desktop app runs without Python installed,
// then starts the result once to prove that nothing is missing from it.
import { spawn, spawnSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { isWindows, requirePython, root } from './lib.mjs'

const python = requirePython()
const output = path.join(root, 'build', 'backend')
const result = spawnSync(
  python,
  [
    '-m', 'PyInstaller',
    path.join('backend', 'run.py'),
    '--name', 'bmm-backend',
    '--onedir',
    // A console program can be watched through stdin. Electron starts it without a window.
    '--console',
    '--noconfirm',
    '--log-level', 'WARN',
    '--paths', 'backend',
    '--distpath', output,
    '--workpath', path.join(root, 'build', 'pyinstaller'),
    '--specpath', path.join(root, 'build', 'pyinstaller'),
    '--icon', path.join(root, 'electron', 'assets', 'icon.ico'),
    // Loaded by name at run time, so PyInstaller can't see it.
    '--collect-data', 'tzdata',
    '--collect-submodules', 'keyring.backends',
    '--exclude-module', 'tkinter',
    '--exclude-module', 'pytest',
  ],
  { cwd: root, stdio: 'inherit' },
)
if (result.status !== 0) process.exit(result.status ?? 1)

const dataDir = mkdtempSync(path.join(tmpdir(), 'bmm-build-'))
const port = 20000 + Math.floor(Math.random() * 20000)
const program = path.join(output, 'bmm-backend', isWindows ? 'bmm-backend.exe' : 'bmm-backend')
const child = spawn(program, {
  env: {
    ...process.env,
    BMM_API_TOKEN: randomBytes(32).toString('hex'),
    BMM_DATA_DIR: dataDir,
    BMM_KEYRING_SERVICE: 'BulkMailMessenger-build-check',
    BMM_PORT: String(port),
    BMM_WATCH_STDIN: '1',
  },
  stdio: ['pipe', 'inherit', 'inherit'],
})
const exited = new Promise((resolve) => child.once('exit', resolve))
let healthy = false
for (let i = 0; i < 150 && !healthy && child.exitCode === null; i++) {
  healthy = await fetch(`http://127.0.0.1:${port}/api/health`).then((response) => response.ok, () => false)
  if (!healthy) await new Promise((resolve) => setTimeout(resolve, 200))
}
child.stdin.end()
await exited
rmSync(dataDir, { recursive: true, force: true })
if (!healthy) {
  console.error('The packaged backend did not start.')
  process.exit(1)
}
console.log(`Backend packaged and checked: ${path.relative(root, program)}`)
