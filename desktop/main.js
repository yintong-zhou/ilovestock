// Desktop window for the local web app: runs `ilovestock serve`, shows it, stops it on close.
import { spawn } from 'node:child_process'
import path from 'node:path'
import readline from 'node:readline'
import { setTimeout as delay } from 'node:timers/promises'
import { pathToFileURL } from 'node:url'
import { app, BrowserWindow, dialog, ipcMain, Menu } from 'electron'

const ASK_PIN = 'ilovestock: set PIN' // printed by `serve` (cli.py) when no PIN is set
// Installed: the bundled Python (resources/python). From the repo: `ilovestock` on the PATH.
const [bin, cli] = app.isPackaged
  ? [path.join(process.resourcesPath, 'python', 'python.exe'), ['-m', 'ilovestock']]
  : [process.env.ILOVESTOCK_BIN || 'ilovestock', []] // e.g. ..\.venv\Scripts\ilovestock.exe
const options = {
  windowsHide: true,
  env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' },
}
const pinPage = path.join(import.meta.dirname, 'pin.html')
const splashPage = path.join(import.meta.dirname, 'splash.html')
const MIN_SPLASH_MS = 3000
let splashDone
let win
let server
let origin // of the running server: the only site the window may navigate to
let quitting = false

function fail(message) {
  if (quitting) return
  quitting = true
  dialog.showErrorBox('iLoveStock', message)
  app.quit()
}

function showSplash() {
  // Start the timer once the animation is loaded. The server starts in parallel.
  splashDone = win.loadFile(splashPage)
    .then(() => delay(MIN_SPLASH_MS))
    .catch((error) => fail(error.message))
}

// The CLI prints its URL before uvicorn starts listening. Keep the splash visible
// instead of navigating to Chromium's connection error page between attempts.
async function openWhenReady(proc, url) {
  if (quitting || proc !== server) return
  try {
    await fetch(url, { method: 'HEAD', redirect: 'manual', signal: AbortSignal.timeout(300) })
  } catch {
    setTimeout(() => openWhenReady(proc, url), 100)
    return
  }
  await splashDone
  if (quitting || proc !== server) return
  origin = new URL(url).origin
  win.loadURL(url)
}

function start() {
  const proc = spawn(bin, [...cli, 'serve'], options)
  let output = ''
  let asked = false
  server = proc
  // The tail only: `serve` writes every warning to stderr, the reason it stopped comes last.
  const keep = (text) => (output = (output + text).slice(-4000))
  readline.createInterface({ input: proc.stdout }).on('line', async (line) => {
    keep(`${line}\n`)
    const url = line.match(/http:\/\/127\.0\.0\.1:\d+/)?.[0]
    if (line === ASK_PIN) {
      await splashDone
      if (quitting || proc !== server) return
      win.loadFile(pinPage, { query: asked ? { error: '1' } : {} }) // asked again: PIN refused
      asked = true
    } else if (url) {
      openWhenReady(proc, url)
    }
  })
  proc.stderr.on('data', keep)
  proc.on('error', (e) => fail(`Cannot start ${bin}: ${e.message}`))
  proc.on('close', () => {
    if (proc === server) fail(`The iLoveStock server stopped.\n\n${output.trim()}`)
  })
}

async function resetPin() {
  const { response } = await dialog.showMessageBox(win, {
    type: 'warning',
    buttons: ['Reset PIN', 'Cancel'],
    defaultId: 1,
    cancelId: 1,
    message: 'Reset the PIN?',
    detail: 'You will choose a new PIN. History, watchlist and settings are kept.',
  })
  if (response !== 0) return
  const old = server
  server = null // its exit is expected now
  old?.kill()
  origin = undefined
  showSplash()
  const reset = spawn(bin, [...cli, 'pin', 'reset', '--yes'], options)
  const code = await new Promise((resolve) => reset.on('close', resolve))
  if (code !== 0) dialog.showErrorBox('iLoveStock', 'The PIN could not be reset.')
  start()
}

function createWindow() {
  win = new BrowserWindow({
    width: 1280,
    height: 860,
    backgroundColor: '#111519',
    icon: path.join(import.meta.dirname, 'logo.png'),
    webPreferences: { preload: path.join(import.meta.dirname, 'preload.cjs') },
  })
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  win.webContents.on('will-navigate', (event, target) => {
    if (new URL(target).origin !== origin) event.preventDefault()
  })
  showSplash()
}

// Only pin.html may answer `serve`, and only with what it accepts (one line, 4 to 8 digits).
ipcMain.on('pin', (event, pin) => {
  if (event.senderFrame?.url.startsWith(pathToFileURL(pinPage).href) && /^\d{4,8}$/.test(pin)) {
    showSplash()
    server?.stdin.write(`${pin}\n`)
  }
})

if (!app.requestSingleInstanceLock()) app.quit()
else
  app.whenReady().then(() => {
    Menu.setApplicationMenu(
      Menu.buildFromTemplate([
        {
          label: 'iLoveStock',
          submenu: [{ label: 'Reset PIN…', click: resetPin }, { type: 'separator' }, { role: 'quit' }],
        },
        { role: 'editMenu' },
        { role: 'viewMenu' },
      ]),
    )
    createWindow()
    start()
  })

// A second double-click on the shortcut brings this window back instead of a second server.
app.on('second-instance', () => {
  if (win?.isMinimized()) win.restore()
  win?.focus()
})
app.on('window-all-closed', () => app.quit())
app.on('before-quit', () => {
  quitting = true
  server?.kill()
})
