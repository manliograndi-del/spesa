import json, urllib.request, traceback
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
out={}
def get(u,data=None,h=None):
    hh={'User-Agent':UA,'Origin':'https://www.rakuten.tv','Referer':'https://www.rakuten.tv/'}; hh.update(h or {})
    try:
        r=urllib.request.urlopen(urllib.request.Request(u,data=data,headers=hh),timeout=30); return r.status,r.read().decode('utf-8','replace')
    except urllib.error.HTTPError as e: return e.code,e.read().decode('utf-8','replace')
q='classification_id=36&device_identifier=web&locale=it&market_code=it'
s,t=get('https://gizmo.rakuten.tv/v3/live_channels?'+q+'&page=1&per_page=5'); out['lista']=[s,t[:1500]]
for cid in ['cinema-italiano','euronews-live-ita']:
  for player in ['web:HLS-NONE:NONE','web:DASH-CENC:WVM']:
    body=json.dumps({"audio_language":"ITA","audio_quality":"2.0","classification_id":36,"content_id":cid,"content_type":"live_channels","device_serial":"not implemented","player":player,"strict_video_quality":False,"subtitle_language":"MIS","video_type":"stream"}).encode()
    s,t=get('https://gizmo.rakuten.tv/v3/avod/streamings?'+q+'&device_stream_audio_quality=2.0&device_stream_hdr_type=NONE&device_stream_video_quality=FHD',data=body,h={'Content-Type':'application/json'})
    out[cid+' '+player]=[s,t[:900]]
json.dump(out,open('casa_esito.json','w'),indent=1,ensure_ascii=False)
