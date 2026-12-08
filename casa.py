import json, urllib.request
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
q='classification_id=36&device_identifier=web&locale=it&market_code=it'
r=urllib.request.urlopen(urllib.request.Request('https://gizmo.rakuten.tv/v3/live_channel_categories?'+q,headers={'User-Agent':UA}),timeout=30)
j=json.loads(r.read()); out={}
for cat in j['data']:
    for ch in (cat.get('live_channels') or []):
        im=ch.get('images') or {}
        out[ch['id']]={'cat':cat.get('name'),'logo':im.get('artwork_negative') or im.get('logo') or im.get('artwork'),'titolo':ch.get('title'),'img':list(im)}
json.dump({'n':len(out),'cat_keys':list(j['data'][0]),'canali':out},open('casa_esito.json','w'),indent=0,ensure_ascii=False)
