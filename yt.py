import json, urllib.request, re, http.cookiejar
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
def vedi(h):
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    try:
        req = urllib.request.Request("https://www.youtube.com/" + h + "/live", headers={"User-Agent": UA, "Accept-Language": "it,en;q=0.8", "Cookie": "CONSENT=YES+1; SOCS=CAI"})
        s = op.open(req, timeout=20).read(3000000).decode("utf-8", "replace")
        g = lambda p: (re.search(p, s) or [None, None])[1]
        return {"canale": g(r'"externalId":"(UC[\w-]{22})"') or g(r'"channelId":"(UC[\w-]{22})"'),
                "nome": g(r'"ownerChannelName":"([^"]+)"') or g(r'<meta property="og:title" content="([^"]+)"'),
                "live": '"isLiveNow":true' in s or '"isLive":true' in s, "titolo": g(r'"title":"([^"]{3,120})"'),
                "video": g(r'"videoId":"([\w-]{11})"'), "embed": '"playableInEmbed":true' in s, "lingua": g(r'"defaultAudioLanguage":"([^"]+)"') or g(r'<html[^>]* lang="([^"]+)"'), "verificato": "BADGE_STYLE_TYPE_VERIFIED" in s or "CHECK_CIRCLE_THICK" in s}
    except Exception as e:
        return {"errore": str(e)[:100]}
def oembed(v):
    try:
        urllib.request.urlopen(urllib.request.Request("https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v=" + v, headers={"User-Agent": UA}), timeout=15).read()
        return True
    except Exception as e:
        return str(e)[:40]
H = json.load(open("handles.json"))
R = {h: vedi(h) for h in H}
for r in R.values():
    if r.get("video"): r["oembed"] = oembed(r["video"])
json.dump(R, open("esito_yt.json", "w"), indent=1, ensure_ascii=False)
