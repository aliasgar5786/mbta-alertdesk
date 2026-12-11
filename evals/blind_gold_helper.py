import json, datetime
from zoneinfo import ZoneInfo
TZ=ZoneInfo('America/New_York')
A=json.load(open('/tmp/ta_blind/mbta_alerts_2026-12-11.json'))['data']
S=json.load(open('/tmp/ta_blind/mbta_stops_2026-12-11.json'))
R=json.load(open('/tmp/ta_blind/mbta_routes_2026-12-11.json'))
def station_of(s):
    if s in S and S[s][1]: return S[s][1]
    return s
def covers(a, day):
    d=datetime.date.fromisoformat(day)
    for p in a['attributes']['active_period']:
        st=datetime.datetime.fromisoformat(p['start']).astimezone(TZ).date()
        en=p['end']
        en=datetime.datetime.fromisoformat(en).astimezone(TZ).date() if en else datetime.date.max
        if st<=d<=en: return True
    return False
def q(route=None, station=None, date=None, effects=None, stop=None):
    out=[]
    for a in A:
        ie=a['attributes']['informed_entity']
        ok=True
        if route:
            rs=[route] if isinstance(route,str) else route
            ok = ok and any(e.get('route') in rs for e in ie)
        if station:
            ok = ok and any(e.get('stop') and station_of(e['stop'])==station for e in ie)
        if stop:
            ok = ok and any(e.get('stop')==stop for e in ie)
        if effects: ok = ok and a['attributes']['effect'] in effects
        if date: ok = ok and covers(a,date)
        if ok: out.append(a['id'])
    return out
def show(ids):
    for i in ids:
        a=[x for x in A if x['id']==i][0]['attributes']
        print(i,a['effect'],a['header'][:110])
