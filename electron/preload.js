// Everything the page can ask of the desktop app. No Node.js access, tokens or passwords.
const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('bmm', {
  isDesktop: true,
  platform: process.platform,
  restartBackend: () => ipcRenderer.invoke('restart-backend'),
  onBackendDown: (listener) => {
    const handler = () => listener()
    ipcRenderer.on('backend-down', handler)
    return () => ipcRenderer.off('backend-down', handler)
  },
})
