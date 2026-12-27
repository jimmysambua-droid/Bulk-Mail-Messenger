// Creates backend/.venv and installs the Python dependencies.
import { spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import path from 'node:path'
import { isWindows, root, venvPython } from './lib.mjs'

function run(command, args) {
  const result = spawnSync(command, args, { cwd: root, stdio: 'inherit' })
  if (result.error || result.status !== 0) {
    console.error(`Failed: ${command} ${args.join(' ')}`)
    process.exit(1)
  }
}

if (!existsSync(venvPython)) {
  const python = process.env.PYTHON || (isWindows ? 'python' : 'python3')
  run(python, ['-c', 'import sys; sys.exit("Python 3.11 or newer is required") if sys.version_info < (3, 11) else None'])
  run(python, ['-m', 'venv', path.join('backend', '.venv')])
}
run(venvPython, ['-m', 'pip', 'install', '--disable-pip-version-check', '-r', path.join('backend', 'requirements-dev.txt')])
console.log('\nPython environment ready. Start the app with "npm run dev".')
