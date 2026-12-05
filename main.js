// Etere per PC: apre https://spesato.it/radio/ in una finestra sua e fa passare i flussi video "come un'app":
// aggiunge i permessi che i browser chiedono (CORS), lascia passare i flussi http e manda Referer / User-Agent
// quando un canale li vuole. Così si vedono anche i canali di tv_app.json (Rai, Cuba, RTP...).
const { app, BrowserWindow, session, shell, ipcMain, Menu } = require('electron');
const path = require('path');

const CASA = 'spesato.it';
const SITO = 'https://spesato.it/radio/';
const SITO_TV = 'https://spesato.it/radio/televisore/';
const referer = new Map([['teveo.cu', 'https://teveo.cu/']]);
const agenti = new Map();
const diario = [];
function annota(r) { diario.push(r); while (diario.length > 12) diario.shift(); }
function per(mappa, host) {
  for (const [k, v] of mappa) if (host === k || host.endsWith('.' + k)) return v;
  return null;
}
function nostro(u) { try { const h = new URL(u).hostname; return h === CASA || h.endsWith('.' + CASA); } catch (e) { return true; } }
const NON_TOCCARE = /(^|\.)(jsdelivr\.net|unpkg\.com|wsrv\.nl|flagcdn\.com|googleapis\.com|gstatic\.com|wikimedia\.org|wikipedia\.org|youtube\.com|youtube-nocookie\.com|ytimg\.com|google\.com|doubleclick\.net)$/;
function daToccare(d) {
  if (nostro(d.url)) return false;
  let h = ''; try { h = new URL(d.url).hostname; } catch (e) { return false; }
  if (NON_TOCCARE.test(h)) return false;
  return d.resourceType === 'xhr' || d.resourceType === 'media' || d.resourceType === 'other' || d.resourceType === 'fetch';
}

ipcMain.on('referer', (e, h, r) => { if (h && r) referer.set(String(h).toLowerCase(), String(r)); });
ipcMain.on('agente', (e, h, a) => { if (h && a) agenti.set(String(h).toLowerCase(), String(a)); });
ipcMain.on('diario', (e) => { e.returnValue = diario.join('\n'); });

if (!app.requestSingleInstanceLock()) app.quit();
let finestra = null;

function crea() {
  const s = session.defaultSession;
  s.webRequest.onBeforeSendHeaders((d, cb) => {
    const h = d.requestHeaders;
    if (daToccare(d)) {
      const host = new URL(d.url).hostname.toLowerCase();
      const r = per(referer, host), a = per(agenti, host);
      if (r) { h['Referer'] = r; h['Origin'] = r.replace(/\/+$/, ''); }
      else { delete h['Origin']; }
      if (a) h['User-Agent'] = a;
    }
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
  s.webRequest.onCompleted((d) => { if (daToccare(d)) annota(d.statusCode + ' ' + d.url.slice(0, 110)); });
  s.webRequest.onErrorOccurred((d) => { if (daToccare(d)) annota('ERRORE ' + d.error + ' ' + d.url.slice(0, 110)); });

  finestra = new BrowserWindow({
    width: 1360, height: 860, minWidth: 360, minHeight: 500,
    title: 'Etere', backgroundColor: '#0b0e17', autoHideMenuBar: true,
    icon: path.join(__dirname, 'build', 'icon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true, sandbox: false,
      allowRunningInsecureContent: true,
      autoplayPolicy: 'no-user-gesture-required',
    },
  });
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: 'Etere', submenu: [
      { label: 'Sito', accelerator: 'F1', click: () => finestra.loadURL(SITO) },
      { label: 'Versione televisore', accelerator: 'F2', click: () => finestra.loadURL(SITO_TV) },
      { label: 'Ricarica', accelerator: 'F5', click: () => finestra.webContents.reloadIgnoringCache() },
      { label: 'Ricarica tutto', accelerator: 'CommandOrControl+F5', click: () => session.defaultSession.clearCache().finally(() => finestra.webContents.reloadIgnoringCache()) },
      { label: 'Schermo intero', accelerator: 'F11', click: () => finestra.setFullScreen(!finestra.isFullScreen()) },
      { label: 'Indietro', accelerator: 'Alt+Left', click: () => finestra.webContents.navigationHistory.canGoBack() && finestra.webContents.navigationHistory.goBack() },
      { type: 'separator' }, { role: 'quit', label: 'Esci' },
    ] },
  ]));
  // gli altri siti (il sito della TV, YouTube...) si aprono nel browser normale
  finestra.webContents.setWindowOpenHandler(({ url }) => { if (!nostro(url)) shell.openExternal(url); else finestra.loadURL(url); return { action: 'deny' }; });
  finestra.webContents.on('will-navigate', (e, url) => { if (!nostro(url)) { e.preventDefault(); shell.openExternal(url); } });
  finestra.webContents.on('did-fail-load', (e, codice, descr, url, principale) => {
    if (!principale || codice === -3) return;
    finestra.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(
      '<body style="background:#0b0e17;color:#eee;font-family:sans-serif;display:grid;place-items:center;height:90vh;text-align:center">' +
      '<div><h2>Etere non riesce a collegarsi</h2><p>Controlla che internet funzioni.</p>' +
      '<button style="font-size:20px;padding:12px 28px;border-radius:28px;border:0;background:#e9c46a" onclick="location.href=\'' + SITO + '\'">Riprova</button></div></body>'));
  });
  // ogni volta che si apre, si dimentica la copia vecchia delle pagine: si vede sempre l'ultima versione
  session.defaultSession.clearCache().finally(() => finestra.loadURL(SITO));
}

app.on('second-instance', () => { if (finestra) { if (finestra.isMinimized()) finestra.restore(); finestra.focus(); } });
app.whenReady().then(crea);
app.on('window-all-closed', () => app.quit());
