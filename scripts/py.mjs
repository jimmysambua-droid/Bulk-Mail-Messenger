// Runs the project's own Python: node scripts/py.mjs -m pytest
import { spawnSync } from 'node:child_process'
import { requirePython, root } from './lib.mjs'

const result = spawnSync(requirePython(), process.argv.slice(2), { cwd: root, stdio: 'inherit' })
process.exit(result.status ?? 1)
