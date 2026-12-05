/* Service worker di Etere: serve solo a rendere Etere installabile come app.
   Non mette niente da parte: radio, TV e pagine arrivano sempre fresche dalla rete.
   Se manca la connessione, al posto della pagina compare un avviso. */
self.addEventListener('install', function(){ self.skipWaiting(); });
self.addEventListener('activate', function(e){ e.waitUntil(self.clients.claim()); });
self.addEventListener('fetch', function(e){
  if (e.request.mode !== 'navigate') return;
  e.respondWith(fetch(e.request).catch(function(){
    return new Response('<!DOCTYPE html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
      '<title>Etere</title><body style="margin:0;height:100vh;display:grid;place-items:center;background:#05070d;color:#f4efe6;font:20px system-ui,sans-serif;text-align:center">' +
      '<div><div style="font:600 48px Georgia,serif">Et<span style="color:#ffc061">e</span>re</div><p>Manca la connessione a internet.<br>Etere torna appena sei di nuovo in rete.</p>' +
      '<p><a href="" style="color:#ffc061">Riprova</a></p></div>', {headers: {'Content-Type': 'text/html; charset=utf-8'}});
  }));
});
