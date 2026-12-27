import { existsSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

export const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
export const isWindows = process.platform === 'win32'
export const venvPython = path.join(
  root,
  'backend',
  '.venv',
  ...(isWindows ? ['Scripts', 'python.exe'] : ['bin', 'python']),
)

export function requirePython() {
  if (!existsSync(venvPython)) {
    console.error('The Python environment is missing. Run "npm run setup" first.')
    process.exit(1)
  }
  return venvPython
}
