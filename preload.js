// Quello che le pagine di Etere possono chiedere al programma (lo stesso "EtereApp" dell'app Android)
const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('EtereApp', {
  tv: () => false,
  pc: () => true,
  versione: () => 4,
  referer: (server, da) => ipcRenderer.send('referer', server, da),
  agente: (server, ua) => ipcRenderer.send('agente', server, ua),
  diario: () => ipcRenderer.sendSync('diario'),
});
