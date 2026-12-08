// Etere Casa per PC: la stessa guida dell'app per il televisore (cartella "casa", dentro il programma).
// La pagina si apre all'indirizzo https://spesato.it/casa/ ma i suoi file li dà il programma: non stanno sul sito.
// I flussi video passano "come un'app": il programma aggiunge i permessi che i browser chiedono (CORS).
const { app, BrowserWindow, session, shell, ipcMain, Menu, net } = require('electron');
const path = require('path');
const fs = require('fs');

const PAGINA = 'https://spesato.it/casa/';
const CARTELLA = path.join(__dirname, 'casa');
const TIPI = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript', '.json': 'application/json', '.css': 'text/css', '.png': 'image/png' };
const NON_TOCCARE = /(^|\.)(spesato\.it|jsdelivr\.net|wsrv\.nl|googleapis\.com|gstatic\.com|wikimedia\.org|youtube\.com|youtube-nocookie\.com|ytimg\.com|google\.com|googlevideo\.com|doubleclick\.net|githubusercontent\.com)$/;
function daToccare(d) {
  let h = ''; try { h = new URL(d.url).hostname; } catch (e) { return false; }
  if (NON_TOCCARE.test(h)) return false;
  return d.resourceType === 'xhr' || d.resourceType === 'media' || d.resourceType === 'other' || d.resourceType === 'fetch';
}
function fuori(u) {
  try { const x = new URL(u); return !/^https?:$/.test(x.protocol) || x.hostname !== 'spesato.it' || !x.pathname.startsWith('/casa/'); }
  catch (e) { return true; }
}

// la pagina chiede a Pluto TV il flusso del canale (come fa l'app Android)
ipcMain.on('scarica', async (e, url, autorizzazione) => {
  try {
    if (!/^https:\/\//.test(url)) { e.returnValue = ''; return; }
    const r = await net.fetch(url, { headers: autorizzazione ? { Authorization: autorizzazione } : {}, bypassCustomProtocolHandlers: true });
    e.returnValue = await r.text();
  } catch (err) { e.returnValue = ''; }
});
ipcMain.on('esci', () => app.quit());

if (!app.requestSingleInstanceLock()) app.quit();
let finestra = null;

function crea() {
  const s = session.defaultSession;
  // https://spesato.it/casa/... -> file del programma; tutto il resto va su internet normalmente
  s.protocol.handle('https', async (req) => {
    const u = new URL(req.url);
    if (u.hostname === 'spesato.it' && u.pathname.startsWith('/casa/')) {
      let nome = decodeURIComponent(u.pathname.slice('/casa/'.length)) || 'index.html';
      if (nome.includes('..')) nome = 'index.html';
      const file = path.join(CARTELLA, nome);
      if (!fs.existsSync(file)) return new Response('', { status: 404 });
      return new Response(fs.readFileSync(file), { headers: { 'Content-Type': TIPI[path.extname(file)] || 'application/octet-stream' } });
    }
    return net.fetch(req, { bypassCustomProtocolHandlers: true });
  });
  s.webRequest.onBeforeSendHeaders((d, cb) => {
    const h = d.requestHeaders;
    if (daToccare(d)) delete h['Origin'];
    cb({ requestHeaders: h });
  });
  s.webRequest.onHeadersReceived((d, cb) => {
    if (!daToccare(d)) return cb({});
    const h = d.responseHeaders || {};
    for (const k of Object.keys(h)) if (/^access-control-allow-(origin|credentials)$/i.test(k)) delete h[k];
    h['Access-Control-Allow-Origin'] = ['*'];
    h['Access-Control-Expose-Headers'] = ['*'];
    cb({ responseHeaders: h });
  });

  finestra = new BrowserWindow({
    width: 1440, height: 900, minWidth: 480, minHeight: 500,
    title: 'Etere Casa', backgroundColor: '#0b0e17', autoHideMenuBar: true,
    icon: path.join(__dirname, 'build', 'icon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true, sandbox: false,
      autoplayPolicy: 'no-user-gesture-required',
    },
  });
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: 'Etere Casa', submenu: [
      { label: 'Ricarica', accelerator: 'F5', click: () => finestra.webContents.reloadIgnoringCache() },
      { label: 'Schermo intero', accelerator: 'F11', click: () => finestra.setFullScreen(!finestra.isFullScreen()) },
      { type: 'separator' }, { role: 'quit', label: 'Esci' },
    ] },
  ]));
  finestra.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: 'deny' }; });
  finestra.webContents.on('will-navigate', (e, url) => { if (fuori(url)) { e.preventDefault(); shell.openExternal(url); } });
  session.defaultSession.clearCache().finally(() => finestra.loadURL(PAGINA));
}

app.on('second-instance', () => { if (finestra) { if (finestra.isMinimized()) finestra.restore(); finestra.focus(); } });
app.whenReady().then(crea);
app.on('window-all-closed', () => app.quit());
