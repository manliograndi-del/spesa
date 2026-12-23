package it.spesato.etere;

import android.app.Activity;
import android.app.UiModeManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import androidx.media3.common.MediaItem;
import androidx.media3.common.MimeTypes;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.Player;
import androidx.media3.common.VideoSize;
import androidx.media3.datasource.DefaultHttpDataSource;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.hls.HlsMediaSource;
import androidx.media3.ui.AspectRatioFrameLayout;
import androidx.media3.ui.PlayerView;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.FilterInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Etere per Android (telefono e televisore).
 * Apre il sito spesato.it/radio dentro l'app. In più:
 *  - il tasto Indietro torna davvero indietro nelle pagine di Etere;
 *  - i flussi video e audio passano dall'app, che li chiede lei ai server:
 *    così si vedono anche i canali che un sito non può mostrare
 *    (server che non permettono altri siti, flussi http, server che vogliono un "Referer").
 */
public class MainActivity extends Activity {
    // Etere Casa: la pagina sta DENTRO l'app (cartella assets/casa), non sul sito
    static final String SITO = "https://spesato.it/casa/";
    static final String SITO_TV = "https://spesato.it/casa/tv.html";
    static final String CASA = "spesato.it";
    volatile String paginaHost = CASA;

    WebView web;
    /** il lettore video di Android: sta SOTTO la pagina, che diventa trasparente mentre si guarda */
    PlayerView schermo;
    ExoPlayer lettore;
    int giroVideo = 0;
    /** riquadro dell'anteprima, in pixel della pagina (null = tutto schermo) */
    float[] riquadro = null;
    FrameLayout radice;
    View schermoIntero;
    WebChromeClient.CustomViewCallback chiudiSchermo;
    boolean televisore;
    String agente;
    /** server -> Referer da mandare (lo può dire anche la pagina con EtereApp.referer) */
    final Map<String, String> referer = new ConcurrentHashMap<>();
    /** server -> User-Agent da mandare (alcune TV vogliono quello di un browser preciso) */
    final Map<String, String> agenti = new ConcurrentHashMap<>();
    /** le ultime richieste di flussi, per capire perché un canale non parte */
    final java.util.ArrayDeque<String> diario = new java.util.ArrayDeque<>();
    void annota(String riga) {
        synchronized (diario) { diario.addLast(riga); while (diario.size() > 12) diario.removeFirst(); }
    }

    static final Pattern MEDIA = Pattern.compile("\\.(m3u8|m3u|ts|m4s|aac|mp3|mp4|m4a|key|vtt|webvtt|mpd)(\\?|$)", Pattern.CASE_INSENSITIVE);
    static final Pattern NON_TOCCARE = Pattern.compile("(^|\\.)(jsdelivr\\.net|unpkg\\.com|wsrv\\.nl|flagcdn\\.com|googleapis\\.com|gstatic\\.com|wikimedia\\.org|wikipedia\\.org|youtube\\.com|youtube-nocookie\\.com|ytimg\\.com|googlevideo\\.com|ggpht\\.com|doubleclick\\.net|github\\.io|githubusercontent\\.com)$");

    @Override
    protected void onCreate(Bundle stato) {
        super.onCreate(stato);
        UiModeManager ui = (UiModeManager) getSystemService(UI_MODE_SERVICE);
        televisore = (ui != null && ui.getCurrentModeType() == Configuration.UI_MODE_TYPE_TELEVISION)
                || !getPackageManager().hasSystemFeature(PackageManager.FEATURE_TOUCHSCREEN);
        referer.put("teveo.cu", "https://teveo.cu/");
        // alcuni server (per esempio quelli della Rai) danno un "biglietto" come cookie con la prima lista
        // e lo vogliono indietro per i pezzi del video: l'app li ricorda come un browser
        if (!(java.net.CookieHandler.getDefault() instanceof java.net.CookieManager))
            java.net.CookieHandler.setDefault(new java.net.CookieManager(null, java.net.CookiePolicy.ACCEPT_ALL));

        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        radice = new FrameLayout(this);
        radice.setBackgroundColor(Color.parseColor("#0b0e17"));
        schermo = new PlayerView(this);
        schermo.setUseController(false);
        schermo.setResizeMode(AspectRatioFrameLayout.RESIZE_MODE_FIT);
        schermo.setShutterBackgroundColor(Color.BLACK);
        schermo.setFocusable(false);
        // il lettore non deve mai prendersi i tasti del telecomando
        schermo.setDescendantFocusability(ViewGroup.FOCUS_BLOCK_DESCENDANTS);
        schermo.setVisibility(View.GONE);
        radice.addView(schermo, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        web = new WebView(this);
        radice.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(radice);
        if (televisore) nascondiBarre(true);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setSupportZoom(false);
        s.setUserAgentString(s.getUserAgentString() + " EtereApp/1" + (televisore ? " EtereTV" : ""));
        agente = s.getUserAgentString().replace(" EtereApp/1", "").replace(" EtereTV", "");
        web.setBackgroundColor(Color.parseColor("#0b0e17"));
        web.addJavascriptInterface(new Ponte(), "EtereApp");
        // i lettori dei siti delle TV a volte usano cookie di altri server
        android.webkit.CookieManager.getInstance().setAcceptThirdPartyCookies(web, true);
        web.setWebViewClient(new Cliente());
        web.setWebChromeClient(new Cromo());
        if (televisore) web.requestFocus();

        // sul televisore si riparte sempre dalla schermata dei canali, mai da una pagina rimasta in memoria
        if (stato != null && !televisore) web.restoreState(stato);
        else web.loadUrl(indirizzoIniziale(getIntent()));
    }

    String indirizzoIniziale(Intent i) {
        Uri u = i != null ? i.getData() : null;
        if (u != null && CASA.equals(u.getHost())) return u.toString();
        return televisore ? SITO_TV : SITO;
    }

    @Override
    protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        if (i.getData() != null) web.loadUrl(indirizzoIniziale(i));
    }

    @Override
    protected void onSaveInstanceState(Bundle b) {
        super.onSaveInstanceState(b);
        web.saveState(b);
    }

    /** le frecce e OK del telecomando l'app li legge lei e li passa alla pagina del televisore:
        così funzionano qualunque cosa abbia il "fuoco" sullo schermo */
    @Override
    public boolean dispatchKeyEvent(android.view.KeyEvent e) {
        String u = web == null ? null : web.getUrl();
        if (schermoIntero == null && u != null && u.startsWith(SITO_TV)) {
            String t = null;
            switch (e.getKeyCode()) {
                case android.view.KeyEvent.KEYCODE_DPAD_UP: t = "su"; break;
                case android.view.KeyEvent.KEYCODE_DPAD_DOWN: t = "giu"; break;
                case android.view.KeyEvent.KEYCODE_DPAD_LEFT: t = "sx"; break;
                case android.view.KeyEvent.KEYCODE_DPAD_RIGHT: t = "dx"; break;
                case android.view.KeyEvent.KEYCODE_DPAD_CENTER:
                case android.view.KeyEvent.KEYCODE_ENTER:
                case android.view.KeyEvent.KEYCODE_NUMPAD_ENTER: t = "ok"; break;
                case android.view.KeyEvent.KEYCODE_CHANNEL_UP:
                case android.view.KeyEvent.KEYCODE_PAGE_UP: t = "cpiu"; break;
                case android.view.KeyEvent.KEYCODE_CHANNEL_DOWN:
                case android.view.KeyEvent.KEYCODE_PAGE_DOWN: t = "cmeno"; break;
            }
            if (t != null) {
                if (e.getAction() == android.view.KeyEvent.ACTION_DOWN && !(t.equals("ok") && e.getRepeatCount() > 0))
                    web.evaluateJavascript("window.tasto&&tasto('" + t + "')", null);
                return true;
            }
        }
        return super.dispatchKeyEvent(e);
    }

    @Override
    public void onBackPressed() {
        if (schermoIntero != null) { esciSchermoIntero(); return; }
        // la pagina Casa decide lei: chiude il video, torna al menù in alto, oppure chiede se uscire
        String u = web.getUrl();
        if (u != null && u.startsWith(SITO)) {
            web.evaluateJavascript("window.indietro?indietro():'no'", r -> {
                if (r == null || r.contains("no")) { if (web.canGoBack()) web.goBack(); else moveTaskToBack(true); }
            });
            return;
        }
        if (web.canGoBack()) { web.goBack(); return; }
        moveTaskToBack(true);
    }

    @Override
    protected void onPause() { super.onPause(); web.onPause(); if (lettore != null) lettore.pause(); }

    @Override
    protected void onDestroy() { if (lettore != null) lettore.release(); super.onDestroy(); }

    /** telefono in verticale: video in alto (16:9) e l'elenco sotto; girato: tutto schermo */
    void disponi() {
        if (schermo == null) return;
        boolean verticale = !televisore && getResources().getConfiguration().orientation == Configuration.ORIENTATION_PORTRAIT;
        FrameLayout.LayoutParams lp;
        if (riquadro != null) {
            // la pagina dà il riquadro in frazioni della sua finestra: così combacia qualunque sia lo zoom del televisore
            int W = web.getWidth() > 0 ? web.getWidth() : radice.getWidth(), H = web.getHeight() > 0 ? web.getHeight() : radice.getHeight();
            lp = new FrameLayout.LayoutParams(Math.round(riquadro[2] * W), Math.round(riquadro[3] * H), Gravity.TOP | Gravity.START);
            lp.leftMargin = Math.round(riquadro[0] * W);
            lp.topMargin = Math.round(riquadro[1] * H);
            verticale = true; // le barre restano come sono
        } else if (verticale) {
            int w = radice.getWidth() > 0 ? radice.getWidth() : getResources().getDisplayMetrics().widthPixels;
            lp = new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, w * 9 / 16, Gravity.TOP);
        } else lp = new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT);
        schermo.setLayoutParams(lp);
        if (!televisore) nascondiBarre(!verticale && schermo.getVisibility() == View.VISIBLE);
    }

    @Override
    public void onConfigurationChanged(Configuration c) {
        super.onConfigurationChanged(c);
        radice.post(this::disponi);
    }

    void allaPagina(String js) { runOnUiThread(() -> web.evaluateJavascript(js, null)); }

    /** il rinviatore Rai risponde con l'indirizzo vero: lo si cerca prima di dare il video al lettore */
    String risolvi(String url) {
        if (!url.contains("relinkerServlet")) return url;
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
            c.setRequestProperty("User-Agent", agente);
            c.setConnectTimeout(10000); c.setReadTimeout(15000);
            InputStream in = c.getInputStream();
            String fine = c.getURL().toString();
            String t = leggi(in);
            if (t.startsWith("#EXTM3U")) return fine;
            Matcher m = Pattern.compile("(https?:(?:\\\\?/){2}[^\\s\"'<>\\]]+?\\.m3u8[^\\s\"'<>\\]]*)").matcher(t);
            if (m.find()) return m.group(1).replace("\\/", "/").replace("&amp;", "&");
            m = Pattern.compile("(https?://[^\\s\"<>\\]]+)").matcher(t);
            if (m.find()) return m.group(1).replace("&amp;", "&");
        } catch (Exception e) { annota("rinvio: " + e); }
        return url;
    }

    void avviaVideo(String url, int mio) {
        if (mio != giroVideo) return;
        if (lettore == null) {
            lettore = new ExoPlayer.Builder(this).build();
            schermo.setPlayer(lettore);
            lettore.addListener(new Player.Listener() {
                @Override public void onPlayerError(PlaybackException e) {
                    annota("lettore: " + e.getErrorCodeName());
                    allaPagina("window.videoGuasto&&videoGuasto(" + JSONQ(e.getErrorCodeName()) + ")");
                }
                @Override public void onVideoSizeChanged(VideoSize v) {
                    if (v.width > 0) allaPagina("window.videoParte&&videoParte(" + v.width + "," + v.height + ")");
                }
                @Override public void onIsPlayingChanged(boolean si) {
                    if (si) allaPagina("window.videoParte&&videoParte(0,0)");
                }
            });
        }
        DefaultHttpDataSource.Factory rete = new DefaultHttpDataSource.Factory()
                .setUserAgent(agente).setAllowCrossProtocolRedirects(true)
                .setConnectTimeoutMs(10000).setReadTimeoutMs(20000);
        MediaItem m = new MediaItem.Builder().setUri(url).setMimeType(MimeTypes.APPLICATION_M3U8).build();
        lettore.setMediaSource(new HlsMediaSource.Factory(rete).setAllowChunklessPreparation(true).createMediaSource(m));
        lettore.prepare();
        lettore.setPlayWhenReady(true);
        schermo.setVisibility(View.VISIBLE);
        disponi();
        web.setBackgroundColor(Color.TRANSPARENT);
        web.requestFocus();
    }

    static String JSONQ(String s) { return "'" + (s == null ? "" : s.replace("\\", "").replace("'", "")) + "'"; }

    @Override
    protected void onResume() { super.onResume(); web.onResume(); if (televisore) web.evaluateJavascript("window.riprendi&&riprendi()", null); if (televisore || schermoIntero != null) nascondiBarre(true); }

    void nascondiBarre(boolean via) {
        Window w = getWindow();
        if (Build.VERSION.SDK_INT >= 30) {
            w.setDecorFitsSystemWindows(!via);
            WindowInsetsController c = w.getInsetsController();
            if (c == null) return;
            if (via) {
                c.hide(WindowInsets.Type.statusBars() | WindowInsets.Type.navigationBars());
                c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            } else c.show(WindowInsets.Type.statusBars() | WindowInsets.Type.navigationBars());
        } else {
            w.getDecorView().setSystemUiVisibility(via
                    ? View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                      | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                    : 0);
        }
    }

    void esciSchermoIntero() {
        if (chiudiSchermo != null) chiudiSchermo.onCustomViewHidden();
    }

    /** Quello che la pagina può chiedere all'app */
    class Ponte {
        // solo le pagine di Etere possono usare questi comandi, non i siti delle TV aperti dentro l'app
        boolean nostra() { String h = paginaHost; return h.equals(CASA) || h.endsWith("." + CASA); }
        @JavascriptInterface public boolean tv() { return televisore; }
        @JavascriptInterface public int versione() { return 15; }
        /** il numero della versione installata: si legge in alto sullo schermo */
        @JavascriptInterface public int build() {
            try { return getPackageManager().getPackageInfo(getPackageName(), 0).versionCode; } catch (Exception e) { return 0; }
        }
        /** la pagina chiede all'app di mostrare il video (sotto la pagina) */
        @JavascriptInterface public void video(String url) {
            if (!nostra() || url == null) return;
            final int mio;
            synchronized (MainActivity.this) { mio = ++giroVideo; }
            new Thread(() -> { String vero = risolvi(url); runOnUiThread(() -> avviaVideo(vero, mio)); }).start();
        }
        @JavascriptInterface public void riquadro(float x, float y, float w, float h) {
            if (!nostra()) return;
            runOnUiThread(() -> { riquadro = w > 0 ? new float[]{x, y, w, h} : null; disponi(); });
        }
        @JavascriptInterface public void esci() { if (nostra()) runOnUiThread(() -> finish()); }
        @JavascriptInterface public void fermaVideo() {
            synchronized (MainActivity.this) { giroVideo++; }
            runOnUiThread(() -> {
                if (lettore != null) { lettore.stop(); lettore.clearMediaItems(); }
                schermo.setVisibility(View.GONE);
                if (!televisore) nascondiBarre(false);
                web.setBackgroundColor(Color.parseColor("#0b0e17"));
            });
        }
        /** legge un indirizzo come farebbe un'app (per chiedere a Pluto TV il flusso del canale) */
        @JavascriptInterface public String scarica(String indirizzo) { return scaricaCon(indirizzo, null); }
        @JavascriptInterface public String scaricaCon(String indirizzo, String autorizzazione) {
            if (!nostra() || indirizzo == null || !indirizzo.startsWith("https://")) return "";
            try {
                HttpURLConnection c = (HttpURLConnection) new URL(indirizzo).openConnection();
                if (autorizzazione != null && !autorizzazione.isEmpty()) c.setRequestProperty("Authorization", autorizzazione);
                c.setConnectTimeout(10000); c.setReadTimeout(15000);
                c.setRequestProperty("User-Agent", agente);
                InputStream in = c.getResponseCode() >= 400 ? c.getErrorStream() : c.getInputStream();
                return in == null ? "" : leggi(in);
            } catch (Exception e) { return ""; }
        }
        /** come scaricaCon, ma la pagina non resta ferma ad aspettare: la risposta arriva a scaricato(n, testo) */
        @JavascriptInterface public void scaricaPoi(String n, String indirizzo, String autorizzazione) {
            if (!nostra()) return;
            new Thread(() -> {
                String t = scaricaCon(indirizzo, autorizzazione);
                allaPagina("window.scaricato&&scaricato(" + org.json.JSONObject.quote(n) + ","
                        + org.json.JSONObject.quote(t).replace("\u2028", " ").replace("\u2029", " ") + ")");
            }).start();
        }
        @JavascriptInterface public String diario() {
            if (!nostra()) return "";
            synchronized (diario) { return String.join("\n", diario); }
        }
        @JavascriptInterface public void agente(String server, String ua) {
            if (nostra() && server != null && ua != null && !ua.isEmpty()) agenti.put(server.toLowerCase(), ua);
        }
        /** per i canali che vogliono sapere "da dove" si guarda */
        @JavascriptInterface public void referer(String server, String da) {
            if (nostra() && server != null && da != null) referer.put(server.toLowerCase(), da);
        }
    }

    class Cromo extends WebChromeClient {
        @Override
        public void onShowCustomView(View v, CustomViewCallback cb) {
            if (schermoIntero != null) { cb.onCustomViewHidden(); return; }
            schermoIntero = v;
            chiudiSchermo = cb;
            radice.addView(v, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
            web.setVisibility(View.INVISIBLE);
            nascondiBarre(true);
            v.requestFocus();
        }

        @Override
        public void onHideCustomView() {
            if (schermoIntero == null) return;
            radice.removeView(schermoIntero);
            schermoIntero = null;
            chiudiSchermo = null;
            web.setVisibility(View.VISIBLE);
            if (!televisore) nascondiBarre(false);
            web.requestFocus();
        }

        @Override
        public android.graphics.Bitmap getDefaultVideoPoster() {
            // niente icona grigia "play" prima che il video parta
            return android.graphics.Bitmap.createBitmap(1, 1, android.graphics.Bitmap.Config.ARGB_8888);
        }
    }

    class Cliente extends WebViewClient {
        @Override
        public void onPageStarted(WebView v, String url, android.graphics.Bitmap icona) {
            Uri u = Uri.parse(url);
            paginaHost = u.getHost() == null ? "" : u.getHost().toLowerCase();
        }

        @Override
        public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
            Uri u = r.getUrl();
            String h = u.getHost() == null ? "" : u.getHost();
            if (h.equals(CASA) || h.endsWith("." + CASA)) return false;
            // il lettore YouTube dentro la pagina (iframe) resta dentro Etere: fuori va solo chi apre YouTube a tutta pagina
            if (!r.isForMainFrame()) return false;
            // i siti delle TV si aprono dentro Etere, a tutto schermo; con Indietro si torna all'elenco.
            // Fuori da Etere solo YouTube (meglio la sua app) e i link speciali (WhatsApp, email...)
            String sc = u.getScheme() == null ? "" : u.getScheme();
            boolean fuori = !(sc.equals("http") || sc.equals("https"))
                    || h.endsWith("youtube.com") || h.equals("youtu.be") || h.endsWith("whatsapp.com") || h.endsWith("wa.me")
                    || h.endsWith("play.google.com");
            if (!fuori) return false;
            try { startActivity(new Intent(Intent.ACTION_VIEW, u)); } catch (Exception e) { /* nessuna app adatta */ }
            return true;
        }

        @Override
        public void onReceivedError(WebView v, WebResourceRequest r, android.webkit.WebResourceError e) {
            if (!r.isForMainFrame()) return;
            String torna = r.getUrl().toString().replace("'", "");
            v.loadDataWithBaseURL(null,
                    "<html><body style='background:#0b0e17;color:#eee;font-family:sans-serif;display:grid;place-items:center;height:90vh;text-align:center'>"
                    + "<div><h2>Etere non riesce a collegarsi</h2><p>Controlla che internet funzioni.</p>"
                    + "<button autofocus style='font-size:22px;padding:14px 30px;border-radius:30px;border:0;background:#e9c46a' "
                    + "onclick=\"location.href='" + torna + "'\">Riprova</button></div></body></html>",
                    "text/html", "utf-8", null);
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
            Uri u = r.getUrl();
            if (CASA.equals(u.getHost()) && u.getPath() != null && u.getPath().startsWith("/casa/")) return pagina(u.getPath());
            if (!"GET".equalsIgnoreCase(r.getMethod()) || r.isForMainFrame()) return null;
            String h = u.getHost() == null ? "" : u.getHost().toLowerCase();
            String s = u.getScheme() == null ? "" : u.getScheme();
            if (h.equals(CASA) || h.endsWith("." + CASA) || NON_TOCCARE.matcher(h).find()) return null;
            String url = u.toString();
            boolean media = MEDIA.matcher(u.getPath() == null ? "" : u.getPath()).find()
                    || h.contains("mediapolis") || url.contains("m3u8") || "http".equals(s) || refererPer(h) != null || per(agenti, h) != null;
            if (!media) return null;
            try { return chiedi(url, r.getRequestHeaders()); }
            catch (Exception e) { annota("ERRORE " + e.getClass().getSimpleName() + ": " + e.getMessage() + " " + url); return risposta(502, "Bad Gateway", "text/plain", new ByteArrayInputStream(new byte[0]), null); }
        }
    }

    /** i file della pagina Casa, presi dall'app stessa */
    WebResourceResponse pagina(String percorso) {
        String nome = percorso.substring("/casa/".length());
        if (nome.isEmpty() || nome.endsWith("/")) nome += "index.html";
        if (nome.contains("..")) nome = "index.html";
        String tipo = nome.endsWith(".html") ? "text/html" : nome.endsWith(".js") ? "application/javascript"
                : nome.endsWith(".json") ? "application/json" : nome.endsWith(".css") ? "text/css" : nome.endsWith(".png") ? "image/png" : "application/octet-stream";
        try { return risposta(200, "OK", tipo, getAssets().open("casa/" + nome), null); }
        catch (IOException e) { return risposta(404, "Not Found", "text/plain", new ByteArrayInputStream(new byte[0]), null); }
    }

    String refererPer(String host) { return per(referer, host); }

    static String per(Map<String, String> mappa, String host) {
        for (Map.Entry<String, String> e : mappa.entrySet())
            if (host.equals(e.getKey()) || host.endsWith("." + e.getKey())) return e.getValue();
        return null;
    }

    /** chiede un flusso al server come farebbe un'app, e lo passa alla pagina */
    WebResourceResponse chiedi(String url, Map<String, String> richiesta) throws IOException { return chiedi(url, richiesta, 0); }

    WebResourceResponse chiedi(String url, Map<String, String> richiesta, int salto) throws IOException {
        HttpURLConnection c = null;
        for (int salti = 0; salti < 8; salti++) {
            URL u = new URL(url);
            c = (HttpURLConnection) u.openConnection();
            c.setInstanceFollowRedirects(false);
            c.setConnectTimeout(10000);
            c.setReadTimeout(20000);
            String ua = per(agenti, u.getHost().toLowerCase());
            c.setRequestProperty("User-Agent", ua != null ? ua : agente);
            String ref = refererPer(u.getHost().toLowerCase());
            if (ref != null) {
                c.setRequestProperty("Referer", ref);
                c.setRequestProperty("Origin", ref.replaceAll("/+$", ""));
            }
            if (richiesta != null) {
                for (Map.Entry<String, String> e : richiesta.entrySet())
                    if (e.getKey().equalsIgnoreCase("Range")) c.setRequestProperty("Range", e.getValue());
            }
            int codice = c.getResponseCode();
            if (codice >= 300 && codice < 400 && c.getHeaderField("Location") != null) {
                url = new URL(u, c.getHeaderField("Location")).toString();
                String nh = new URL(url).getHost().toLowerCase(), vh = u.getHost().toLowerCase();
                if (refererPer(vh) != null && refererPer(nh) == null) referer.put(nh, refererPer(vh));
                if (per(agenti, vh) != null && per(agenti, nh) == null) agenti.put(nh, per(agenti, vh));
                c.disconnect();
                continue;
            }
            break;
        }
        int codice = c.getResponseCode();
        String tipo = c.getContentType() == null ? "application/octet-stream" : c.getContentType();
        annota(codice + " " + tipo.split(";")[0] + " " + (url.length() > 110 ? url.substring(0, 110) + "…" : url));
        InputStream in = codice >= 400 ? c.getErrorStream() : c.getInputStream();
        if (in == null) in = new ByteArrayInputStream(new byte[0]);
        Map<String, String> extra = new HashMap<>();
        String cr = c.getHeaderField("Content-Range");
        if (cr != null) extra.put("Content-Range", cr);
        String cl = c.getHeaderField("Content-Length");

        boolean lista = tipo.toLowerCase().contains("mpegurl") || url.toLowerCase().contains(".m3u8");
        // "rinvio": un indirizzo che non è il video ma porta al video (il rinviatore Rai, la pagina del lettore di TeVeo...)
        boolean rinvio = (url.contains("relinkerServlet") || tipo.toLowerCase().contains("html") || url.contains("/embed")) && codice < 400;
        if ((lista || rinvio) && codice < 400) {
            String testo = leggi(in);
            if (!testo.startsWith("#EXTM3U") && rinvio && salto < 3) {
                // il rinviatore della Rai a volte risponde con l'indirizzo vero scritto nel testo (o in un XML)
                // prima un indirizzo .m3u8 scritto nella pagina; per il rinviatore Rai anche un indirizzo qualsiasi
                Matcher m = Pattern.compile("(https?:(?:\\\\?/){2}[^\\s\"'<>\\]]+?\\.m3u8[^\\s\"'<>\\]]*)").matcher(testo);
                if (m.find()) return chiedi(m.group(1).replace("\\/", "/").replace("&amp;", "&"), richiesta, salto + 1);
                m = Pattern.compile("(https?://[^\\s\"<>\\]]+)").matcher(testo);
                if (url.contains("relinkerServlet") && m.find()) return chiedi(m.group(1).replace("&amp;", "&"), richiesta, salto + 1);
            }
            if (testo.startsWith("#EXTM3U")) {
                testo = assoluti(testo, url);
                // i pezzi del video possono stare su altri server: hanno bisogno degli stessi permessi
                String h0 = new URL(url).getHost().toLowerCase();
                String r0 = refererPer(h0), a0 = per(agenti, h0);
                if (r0 != null || a0 != null) {
                    Matcher m = Pattern.compile("https?://([^/:\"\\s]+)").matcher(testo);
                    while (m.find()) {
                        String hh = m.group(1).toLowerCase();
                        if (r0 != null && refererPer(hh) == null) referer.put(hh, r0);
                        if (a0 != null && per(agenti, hh) == null) agenti.put(hh, a0);
                    }
                }
                return risposta(codice, "OK", "application/vnd.apple.mpegurl",
                        new ByteArrayInputStream(testo.getBytes(StandardCharsets.UTF_8)), extra);
            }
            annota("testo: " + testo.substring(0, Math.min(160, testo.length())).replace("\n", " "));
            in = new ByteArrayInputStream(testo.getBytes(StandardCharsets.UTF_8));
        } else if (cl != null) extra.put("Content-Length", cl);
        final HttpURLConnection fine = c;
        InputStream corpo = new FilterInputStream(in) {
            @Override public void close() throws IOException { super.close(); fine.disconnect(); }
        };
        String motivo = c.getResponseMessage();
        return risposta(codice, motivo == null || motivo.isEmpty() ? "OK" : motivo, tipo.split(";")[0].trim(), corpo, extra);
    }

    static WebResourceResponse risposta(int codice, String motivo, String tipo, InputStream corpo, Map<String, String> extra) {
        Map<String, String> t = new HashMap<>();
        t.put("Access-Control-Allow-Origin", "*");
        t.put("Access-Control-Expose-Headers", "*");
        t.put("Cache-Control", "no-cache");
        if (extra != null) t.putAll(extra);
        if (codice < 100 || codice > 599 || (codice >= 300 && codice < 400)) codice = 502;
        return new WebResourceResponse(tipo, null, codice, motivo, t, corpo);
    }

    static String leggi(InputStream in) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = in.read(buf)) > 0) b.write(buf, 0, n);
        in.close();
        return b.toString("UTF-8");
    }

    static final Pattern URI_ATTR = Pattern.compile("URI=\"([^\"]+)\"");

    /** dopo un rinvio (per esempio quello della Rai) gli indirizzi relativi della lista vanno resi completi */
    static String assoluti(String testo, String base) throws IOException {
        URL b = new URL(base);
        StringBuilder out = new StringBuilder();
        for (String riga : testo.split("\r?\n")) {
            String t = riga.trim();
            if (t.isEmpty()) { out.append('\n'); continue; }
            if (t.startsWith("#")) {
                Matcher m = URI_ATTR.matcher(t);
                StringBuffer sb = new StringBuffer();
                while (m.find()) m.appendReplacement(sb, Matcher.quoteReplacement("URI=\"" + new URL(b, m.group(1)) + "\""));
                m.appendTail(sb);
                out.append(sb).append('\n');
            } else out.append(new URL(b, t)).append('\n');
        }
        return out.toString();
    }
}
