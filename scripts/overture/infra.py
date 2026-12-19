import re, json, heapq, math, pyarrow.parquet as pq
from shapely import wkb
from shapely.geometry import LineString, Point, mapping
D='/home/user/3city/data/'
R=json.load(open(D+'roads.json'))['features']
MAH={f['properties']['n']:f['properties']['c'] for f in json.load(open(D+'mahalle.json'))['features']}
W={'trunk':1,'primary':1,'secondary':1.15,'tertiary':1.4,'unclassified':1.8}
KX=math.cos(math.radians(38.35))*111.32;KY=110.57
def dk(a,b):return math.hypot((a[0]-b[0])*KX,(a[1]-b[1])*KY)
G={}
key=lambda p:(round(p[0],5),round(p[1],5))
for f in R:
    w=W.get(f['properties']['c'])
    if not w:continue
    cs=f['geometry']['coordinates']
    for a,b in zip(cs,cs[1:]):
        ka,kb=key(a),key(b);l=dk(a,b)*w
        G.setdefault(ka,[]).append((kb,l));G.setdefault(kb,[]).append((ka,l))
nodes=list(G)
seen={};st=[min(nodes,key=lambda n:dk(n,(38.3208,38.3533)))];seen[st[0]]=1
while st:
    u=st.pop()
    for v,_ in G[u]:
        if v not in seen:seen[v]=1;st.append(v)
nodes=list(seen)
def near(p):return min(nodes,key=lambda n:dk(n,p))
def path(a,b):
    s,t=near(a),near(b);dist={s:0};prev={};h=[(0,s)]
    while h:
        d,u=heapq.heappop(h)
        if u==t:break
        if d>dist[u]:continue
        for v,l in G[u]:
            nd=d+l
            if nd<dist.get(v,1e18):dist[v]=nd;prev[v]=u;heapq.heappush(h,(nd,v))
    out=[t]
    while out[-1]!=s:out.append(prev[out[-1]])
    return out[::-1]
def route(pts):
    c=[]
    for a,b in zip(pts,pts[1:]):
        p=path(a,b);c+=p if not c else p[1:]
    return c
INF=pq.read_table('/home/user/geo/infra.parquet').to_pylist()
stops=[]
for r in INF:
    if r['class'] in('bus_stop','stop_position'):
        g=wkb.loads(r['geometry']);g=g if g.geom_type=='Point' else g.representative_point();stops.append(((g.x,g.y),(r.get('names') or {}).get('primary') or ''))
for r in pq.read_table('/home/user/geo/places.parquet').to_pylist():
    n=(r.get('names') or {}).get('primary') or ''
    if 'Durağı' in n and not re.search(r'(?i)taks|taxi|dolmuş',n):
        g=wkb.loads(r['geometry']);g=g if g.geom_type=='Point' else g.representative_point();stops.append(((g.x,g.y),n))
LINES=[
 ('T1','Trambüs: Maşti – İnönü Üniversitesi','tram','#e24d8b',[(38.2563,38.3417),(38.3208,38.3533),(38.4295,38.3357)],8),
 ('2','Yeşilyurt – Merkez','bus','#338ced',[MAH['Çilesiz'],(38.3208,38.3533)],5),
 ('7','Battalgazi – Merkez','bus','#f2a600',[(38.3635,38.418),(38.3208,38.3533)],5),
 ('11','Bostanbaşı – Merkez','bus','#00a888',[MAH['Bostanbaşı'],(38.3208,38.3533)],4),
 ('16','Tecde – Merkez – Hatunsuyu','bus','#8a6fe0',[MAH['Tecde'],(38.3208,38.3533),MAH['Hatunsuyu']],4),
 ('22','Yakınca – İnönü Üniversitesi','bus','#d6c08f',[MAH['Yakınca'],(38.437,38.327)],3)]
out=[]
for lid,n,typ,col,pts,veh in LINES:
    cs=route(pts);ls=LineString(cs);L=sum(dk(a,b) for a,b in zip(cs,cs[1:]))
    # stops: real stops within 45 m, spaced >=350 m along line
    cand=[]
    for (p,nm) in stops:
        if ls.distance(Point(p))*KX*1000<45:cand.append((ls.project(Point(p),normalized=True),p,nm))
    cand.sort();S=[];last=-1
    for t,p,nm in cand:
        if (t-last)*L>0.35:S.append([round(t,4),round(p[0],5),round(p[1],5),nm,1]);last=t
    # fill gaps >900 m with representative stops (not real)
    full=[[0,cs[0][0],cs[0][1],'',0]]+S+[[1,cs[-1][0],cs[-1][1],'',0]];F=[]
    for a,b in zip(full,full[1:]):
        F.append(a);gap=(b[0]-a[0])*L;k=int(gap//0.7)
        for j in range(1,k+1):
            t=a[0]+(b[0]-a[0])*j/(k+1);q=ls.interpolate(t,normalized=True);F.append([round(t,4),round(q.x,5),round(q.y,5),'',0])
    F.append(full[-1])
    out.append({'id':lid,'n':n,'t':typ,'col':col,'km':round(L,2),'veh':veh,'c':[[round(x,5),round(y,5)] for x,y in cs],'s':F})
    print(lid,round(L,1),'km',len(F),'stops',sum(1 for s in F if s[4]),'real')
json.dump(out,open(D+'transit.json','w'),separators=(',',':'),ensure_ascii=False)
# infrastructure features (real, OSM via Overture)
K={'power_line':'pl','minor_line':'pl','substation':'ss','plant':'pp','generator':'gen','communication_tower':'ct','pipeline':'pi','dam':'dam','power_tower':'pt','railway_station':'rs','bus_station':'bs','traffic_signals':'sig'}
fs=[]
for r in INF:
    k=K.get(r['class'])
    if not k:continue
    g=wkb.loads(r['geometry'])
    if k in('ss','pp','gen','bs','dam') and g.geom_type!='Point':
        g=g.representative_point() if g.geom_type in('Polygon','MultiPolygon') else g.interpolate(.5,normalized=True)
    gm=mapping(g.simplify(0.00005) if g.geom_type=='LineString' else g)
    def rnd(o):
        return [rnd(x) for x in o] if isinstance(o,(list,tuple)) and o and isinstance(o[0],(list,tuple)) else [round(o[0],5),round(o[1],5)]
    fs.append({'type':'Feature','properties':{'k':k,'n':(r.get('names') or {}).get('primary') or ''},'geometry':{'type':gm['type'],'coordinates':rnd(gm['coordinates'])}})
json.dump({'type':'FeatureCollection','features':fs},open(D+'infra.json','w'),separators=(',',':'),ensure_ascii=False)
import collections;print(collections.Counter(f['properties']['k'] for f in fs))
