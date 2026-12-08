import json, urllib.request
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
out={}
def get(u,data=None,h=None):
    hh={'User-Agent':UA,'Origin':'https://www.rakuten.tv','Referer':'https://www.rakuten.tv/'}; hh.update(h or {})
    try:
        r=urllib.request.urlopen(urllib.request.Request(u,data=data,headers=hh),timeout=30); return r.status,r.read().decode('utf-8','replace')
    except urllib.error.HTTPError as e: return e.code,e.read().decode('utf-8','replace')
q='classification_id=36&device_identifier=web&locale=it&market_code=it'
s,t=get('https://gizmo.rakuten.tv/v3/live_channels/cinema-italiano?'+q); j=json.loads(t)
out['labels']=j.get('data',{}).get('labels'); out['keys']=list(j.get('data',{}))
base={"audio_language":"ITA","audio_quality":"2.0","classification_id":36,"content_id":"cinema-italiano","content_type":"live_channels","device_serial":"not implemented","player":"web:HLS-NONE:NONE","strict_video_quality":False,"subtitle_language":"MIS","video_type":"stream","device_stream_video_quality":"FHD","device_stream_hdr_type":"NONE","device_stream_audio_quality":"2.0","device_identifier":"web","video_quality":"FHD","hdr_type":"NONE","app_bundle":"es.rakuten.tv"}
variants={'a':base,'b':{**base,'audio_language':'ita','subtitle_language':'MIS'},'c':{**base,'player':'web:HLS-NONE:NONE','content_type':'live_channels','audio_quality':'2.0','video_type':'stream','subtitle_language':'MIS','audio_language':'MIS'}}
for k,b in variants.items():
    for path in ['/v3/avod/streamings','/v3/me/streamings']:
        s,t=get('https://gizmo.rakuten.tv'+path+'?'+q,data=json.dumps(b).encode(),h={'Content-Type':'application/json'})
        out[k+path]=[s,t[:700]]
json.dump(out,open('casa_esito.json','w'),indent=1,ensure_ascii=False)
