// Quello che la pagina Casa può chiedere al programma (lo stesso "EtereApp" dell'app Android, senza il lettore video nativo)
const { contextBridge, ipcRenderer } = require('electron');
if (location.hostname === 'spesato.it' && location.pathname.startsWith('/casa/')) contextBridge.exposeInMainWorld('EtereApp', {
  tv: () => false,
  pc: () => true,
  versione: () => 1,
  scarica: (url) => ipcRenderer.sendSync('scarica', url, ''),
  scaricaCon: (url, aut) => ipcRenderer.sendSync('scarica', url, aut || ''),
  esci: () => ipcRenderer.send('esci'),
});
