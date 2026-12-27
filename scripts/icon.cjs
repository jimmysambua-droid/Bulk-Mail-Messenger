// Redraws the app icons from frontend/public/icon.svg:  npx electron scripts/icon.cjs
const { app, BrowserWindow } = require('electron')
const { readFileSync, writeFileSync } = require('node:fs')
const path = require('node:path')

const root = path.resolve(__dirname, '..')
const sizes = [16, 24, 32, 48, 64, 128, 256]

app.whenReady().then(async () => {
  const window = new BrowserWindow({ show: false })
  await window.loadURL('data:text/html,<title>icon</title>')
  const svg = readFileSync(path.join(root, 'frontend', 'public', 'icon.svg')).toString('base64')
  const draw = async (size) => {
    const url = await window.webContents.executeJavaScript(`(async () => {
      const image = new Image(${size}, ${size})
      image.src = 'data:image/svg+xml;base64,${svg}'
      await image.decode()
      const canvas = Object.assign(document.createElement('canvas'), { width: ${size}, height: ${size} })
      canvas.getContext('2d').drawImage(image, 0, 0, ${size}, ${size})
      return canvas.toDataURL('image/png')
    })()`)
    return Buffer.from(url.split(',')[1], 'base64')
  }

  writeFileSync(path.join(root, 'electron', 'assets', 'icon.png'), await draw(512))
  // An .ico file is a small directory followed by PNG files.
  const images = []
  for (const size of sizes) images.push(await draw(size))
  const header = Buffer.alloc(6 + 16 * sizes.length)
  header.writeUInt16LE(1, 2)
  header.writeUInt16LE(sizes.length, 4)
  let offset = header.length
  images.forEach((image, index) => {
    const entry = 6 + 16 * index
    header.writeUInt8(sizes[index] % 256, entry)
    header.writeUInt8(sizes[index] % 256, entry + 1)
    header.writeUInt16LE(1, entry + 4)
    header.writeUInt16LE(32, entry + 6)
    header.writeUInt32LE(image.length, entry + 8)
    header.writeUInt32LE(offset, entry + 12)
    offset += image.length
  })
  writeFileSync(path.join(root, 'electron', 'assets', 'icon.ico'), Buffer.concat([header, ...images]))
  app.quit()
})
