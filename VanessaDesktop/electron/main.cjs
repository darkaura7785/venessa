const { app, BrowserWindow, dialog, ipcMain, Menu, session } = require('electron');
const { spawn } = require('node:child_process');
const crypto = require('node:crypto');
const net = require('node:net');
const path = require('node:path');

const hasInstanceLock = app.requestSingleInstanceLock();
if (!hasInstanceLock) app.quit();

let mainWindow = null;
let backend = null;
let apiToken = '';
let apiPort = 0;
let stopping = false;

app.on('second-instance', () => {
  if (mainWindow && !mainWindow.isDestroyed()) {
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.focus();
  }
});

function projectRoot() {
  if (app.isPackaged) return path.resolve(path.dirname(process.execPath), '..', '..');
  return path.resolve(__dirname, '..', '..');
}

function availablePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const address = server.address();
      const port = address.port;
      server.close(error => error ? reject(error) : resolve(port));
    });
  });
}

function authorizedHeaders() { return { 'X-Vanessa-Token': apiToken, 'Content-Type': 'application/json' }; }

async function backendRequest(route, method = 'GET', payload, timeout = 5000) {
  if (!backend || backend.exitCode !== null) throw new Error('Vanessa assistant backend is offline.');
  const response = await fetch(`http://127.0.0.1:${apiPort}${route}`, {
    method, headers: authorizedHeaders(),
    body: payload === undefined ? undefined : JSON.stringify(payload),
    signal: AbortSignal.timeout(timeout),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || `Local assistant returned HTTP ${response.status}.`);
  return result;
}

function trustedRenderer(event) {
  return mainWindow && event.sender === mainWindow.webContents &&
    event.senderFrame?.url?.startsWith('file://') === true;
}

ipcMain.handle('vanessa:status', event => trustedRenderer(event)
  ? backendRequest('/status') : { backend: 'offline', error: 'Untrusted window.' });
ipcMain.handle('vanessa:submit-text', (event, text) => {
  if (!trustedRenderer(event) || typeof text !== 'string' || text.length > 6000) return { accepted: false, error: 'Invalid request.' };
  return backendRequest('/message', 'POST', { text });
});
ipcMain.handle('vanessa:start-listening', event => trustedRenderer(event)
  ? backendRequest('/voice/start', 'POST', {}) : { listening: false });
ipcMain.handle('vanessa:stop-listening', event => trustedRenderer(event)
  ? backendRequest('/voice/stop', 'POST', {}) : { listening: false });
ipcMain.handle('vanessa:speech-output', (event, active) => trustedRenderer(event)
  ? backendRequest('/voice/output', 'POST', { active: Boolean(active) })
  : { active: false });
ipcMain.handle('vanessa:synthesize-speech', (event, text) => {
  if (!trustedRenderer(event) || typeof text !== 'string' || text.length > 6000) {
    return { error: 'Invalid speech request.' };
  }
  return backendRequest('/voice/synthesize', 'POST', { text }, 30_000);
});
ipcMain.handle('vanessa:play-kokoro-audio', (event, audio) => {
  if (!trustedRenderer(event) || typeof audio !== 'string' || audio.length > 12_000_000) {
    return { error: 'Invalid Kokoro audio request.' };
  }
  return backendRequest('/voice/play-kokoro', 'POST', { audio }, 60_000);
});
ipcMain.handle('vanessa:dashboard', (event, kind, payload = {}) => {
  if (!trustedRenderer(event) || !['status', 'geocode', 'weather', 'news', 'action', 'close'].includes(kind)) return { error: 'Invalid dashboard request.' };
  return kind === 'status' ? backendRequest('/dashboard/status', 'GET', undefined, 15_000)
    : backendRequest(`/dashboard/${kind}`, 'POST', payload, 15_000);
});

function createWindow() {
  Menu.setApplicationMenu(null);
  session.defaultSession.setPermissionCheckHandler((requestingWindow, permission, requestingOrigin) => {
    const trustedWindow = requestingWindow === mainWindow?.webContents;
    const trustedOrigin = String(requestingOrigin || '').startsWith('file://');
    return trustedWindow && trustedOrigin && permission === 'media';
  });
  session.defaultSession.setPermissionRequestHandler((requestingWindow, permission, callback, details) => {
    const trustedWindow = requestingWindow === mainWindow?.webContents;
    const trustedOrigin = String(details?.requestingUrl || '').startsWith('file://');
    const requestsCamera = Array.isArray(details?.mediaTypes) && details.mediaTypes.includes('video');
    callback(trustedWindow && trustedOrigin && permission === 'media' && requestsCamera);
  });
  mainWindow = new BrowserWindow({
    title: 'Vanessa · Desktop Assistant', width: 1440, height: 920,
    minWidth: 1060, minHeight: 740, backgroundColor: '#081015',
    autoHideMenuBar: true, show: true,
    webPreferences: {
      preload: path.join(app.getAppPath(), 'electron', 'preload.cjs'),
      contextIsolation: true, nodeIntegration: false, sandbox: true,
      webSecurity: true,
    },
  });
  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  mainWindow.on('closed', () => { mainWindow = null; });
  mainWindow.loadFile(path.join(app.getAppPath(), 'dist', 'index.html')).catch(error => {
    dialog.showErrorBox('Vanessa interface failed to load', error.message);
  });
}

async function startBackend() {
  const root = projectRoot();
  const python = path.join(root, '.venv', 'Scripts', 'python.exe');
  const entry = path.join(root, 'assistant_desktop_entry.py');
  const fs = require('node:fs');
  if (!fs.existsSync(python) || !fs.existsSync(entry)) {
    dialog.showErrorBox('Vanessa could not start', `The existing assistant environment was not found.\n\n${python}`);
    return;
  }
  apiPort = await availablePort();
  apiToken = crypto.randomBytes(32).toString('hex');
  backend = spawn(python, [entry], {
    cwd: root, windowsHide: true, stdio: 'ignore',
    env: { ...process.env, VANESSA_BRIDGE_PORT: String(apiPort), VANESSA_LOCAL_TOKEN: apiToken },
  });
  backend.on('error', error => {
    if (!stopping) dialog.showErrorBox('Vanessa assistant backend failed', error.message);
  });
  backend.on('exit', code => {
    backend = null;
    if (!stopping && code !== 0 && mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send('vanessa:backend-stopped');
    }
  });
  const deadline = Date.now() + 30_000;
  while (Date.now() < deadline && backend && backend.exitCode === null) {
    try { await backendRequest('/status'); return; } catch { await new Promise(resolve => setTimeout(resolve, 350)); }
  }
  if (!stopping && mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('vanessa:backend-stopped');
  }
}

function stopBackend() {
  if (stopping) return;
  stopping = true;
  if (!backend || backend.exitCode !== null) return;
  if (process.platform === 'win32') {
    const killer = spawn('taskkill.exe', ['/PID', String(backend.pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore' });
    killer.on('error', () => backend?.kill());
  } else backend.kill();
}

if (hasInstanceLock) app.whenReady().then(() => {
  createWindow();
  void startBackend();
});
app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
app.on('before-quit', stopBackend);
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
