import json, urllib.request, uuid, traceback
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
out={}
def get(u,data=None,h=None):
    hh={'User-Agent':UA}; hh.update(h or {})
    r=urllib.request.urlopen(urllib.request.Request(u,data=data,headers=hh),timeout=30)
    return r.status,r.read().decode('utf-8','replace')
try:
    cid=str(uuid.uuid4()); ch='5ce4475cd43850831ca91ce7'
    u=('https://boot.pluto.tv/v4/start?appName=web&appVersion=9.0.0&deviceVersion=122.0.0&deviceModel=web&deviceMake=chrome'
       '&deviceType=web&clientID='+cid+'&clientModelNumber=1.0.0&channelID='+ch+'&serverSideAds=false')
    s,t=get(u); j=json.loads(t)
    out['pluto_boot']={'keys':list(j),'servers':j.get('servers'),'params':j.get('stitcherParams'),'tok':len(j.get('sessionToken',''))}
    m=j['servers']['stitcher']+'/v2/stitch/hls/channel/'+ch+'/master.m3u8?'+j['stitcherParams']+'&jwt='+j['sessionToken']+'&masterJWTPassthrough=true'
    s,t=get(m); out['pluto_master']=[s,t[:500]]
    # canali (lista ufficiale)
    s,t=get('https://service-channels.clusters.pluto.tv/v2/guide/channels?channelIds=&offset=0&limit=1000&sort=number%3Aasc',h={'Authorization':'Bearer '+j['sessionToken']})
    out['pluto_canali']=[s,t[:400]]
except Exception: out['pluto_err']=traceback.format_exc()[-800:]
try:
    q='device_identifier=web&device_stream_audio_quality=2.0&device_stream_hdr_type=NONE&device_stream_video_quality=FHD&locale=it&market_code=it&classification_id=36'
    s,t=get('https://gizmo.rakuten.tv/v3/live_channel_categories?'+q); j=json.loads(t)
    out['rk_cat']=[s,t[:300]]
    body=json.dumps({"audio_language":"ITA","audio_quality":"2.0","classification_id":36,"content_id":"rakuten-cinema-italiano","content_type":"live_channels","device_serial":"not implemented","player":"web:HLS-NONE:NONE","strict_video_quality":False,"subtitle_language":"MIS","video_type":"stream","device_stream_video_quality":"FHD"}).encode()
    s,t=get('https://gizmo.rakuten.tv/v3/avod/streamings?'+q,data=body,h={'Content-Type':'application/json'})
    out['rk_stream']=[s,t[:800]]
except Exception as e: out['rk_err']=traceback.format_exc()[-600:]+getattr(e,'read',lambda:b'')().decode()[:400]
json.dump(out,open('casa_esito.json','w'),indent=1,ensure_ascii=False)
