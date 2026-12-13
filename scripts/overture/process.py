import pyarrow.parquet as pq, shapely, json, math, hashlib
from shapely import wkb
from shapely.geometry import mapping, box
import os
OUT=os.environ.get('OUT','data/geo-raw/')  # çıktı klasörü
SRC=os.environ.get('SRC','/tmp/overture/')  # fetch.py çıktıları (div, bld, seg, water .parquet)
def rnd(o,n=5):
    if isinstance(o,(list,tuple)): return [rnd(x,n) for x in o]
    return round(o,n)
def feat(g,props,n=5): m=mapping(g); return {'type':'Feature','properties':props,'geometry':{'type':m['type'],'coordinates':rnd(m['coordinates'],n)}}
d=pq.read_table(SRC+'div.parquet').to_pylist()
cty={r['names']['primary']:wkb.loads(r['geometry']) for r in d if r['subtype']=='county'}
B,Y=cty['Battalgazi'],cty['Yeşilyurt']
json.dump({'type':'FeatureCollection','features':[feat(B.simplify(.0006),{'d':'bg','n':'Battalgazi'}),feat(Y.simplify(.0006),{'d':'ys','n':'Yeşilyurt'})]},open(OUT+'districts.json','w'),separators=(',',':'))
urb=box(38.17,38.27,38.44,38.44)
seen={};
for r in d:
    if r['subtype'] not in('macrohood','neighborhood'):continue
    g=wkb.loads(r['geometry']);c=g.representative_point()
    if not urb.contains(c):continue
    dd='bg' if B.contains(c) else 'ys' if Y.contains(c) else None
    if not dd:continue
    n=r['names']['primary'].replace(' Mahallesi','').strip()
    n={'Yeni Hamam':'Yenihamam','Küçük Mustafa Paşa':'K.Mustafa Paşa'}.get(n,n)
    k=(n,dd)
    if k in seen and seen[k].area>=g.area:continue
    seen[k]=g
mah=[]
for i,((n,dd),g) in enumerate(sorted(seen.items(),key=lambda x:(x[0][1],x[0][0]))):
    if g.geom_type=='MultiPolygon': g=max(g.geoms,key=lambda x:x.area)
    c=g.representative_point()
    mah.append(feat(g.simplify(.00008),{'i':i,'n':n,'d':dd,'c':[round(c.x,5),round(c.y,5)],'a':round(g.area*87.3*111.2,3)}))
json.dump({'type':'FeatureCollection','features':mah},open(OUT+'mahalle.json','w'),separators=(',',':'))
mgeo=[shapely.geometry.shape(f['geometry']) for f in mah]
tree=shapely.STRtree(mgeo)
# buildings
t=pq.read_table(SRC+'bld.parquet').to_pylist()
O=(38.16,38.26);S=1e5
out=[];real=0
KC={'apartments':1,'school':2,'mosque':3,'industrial':4,'hospital':5,'commercial':6,'retail':6,'house':7,'shelter':8,'university':2,'kindergarten':2,'public':9,'civic':9,'government':9}
for r in t:
    g=wkb.loads(r['geometry'])
    if g.geom_type=='MultiPolygon': g=max(g.geoms,key=lambda x:x.area)
    if g.geom_type!='Polygon':continue
    area=g.area*87.3e3*111.2e3
    if area<15:continue
    c=g.representative_point()
    if B.contains(c): dd=1
    elif Y.contains(c): dd=2
    else: continue
    hh=int(hashlib.md5(r['geometry'][:40]).hexdigest()[:6],16)/0xffffff
    cl=KC.get(r['class'] or '',0)
    if r['height']: h=r['height'];e=0
    elif r['num_floors']: h=r['num_floors']*3.1;e=0
    else:
        e=1
        if cl==4: f=1.4+hh
        elif cl==3: f=3
        elif cl==2: f=3+round(hh)
        elif cl==1: f=5+hh*6
        elif area<60: f=1+round(hh)
        elif area<150: f=2+round(hh*2)
        elif area<400: f=3+round(hh*3)
        elif area<1500: f=5+round(hh*5)
        else: f=2+round(hh*2)
        h=f*3.1
    if not e: real+=1
    ix=tree.query(c,predicate='within')
    mi=int(ix[0]) if len(ix) else -1
    gs=g.simplify(.000006)
    co=list(gs.exterior.coords)[:-1]
    if len(co)<3: continue
    arr=[round(h,1),cl*2+e,dd,mi]
    px=py=None
    for x,y in co:
        X=round((x-O[0])*S);Y_=round((y-O[1])*S)
        if px is None: arr+= [X,Y_]
        else: arr+=[X-px,Y_-py]
        px,py=X,Y_
    out.append(arr)
json.dump({'o':O,'s':S,'b':out},open(OUT+'buildings.json','w'),separators=(',',':'))
print('buildings',len(out),'real height',real,'mah',len(mah))
# roads
keep={'motorway','trunk','primary','secondary','tertiary','residential','unclassified','living_street'}
rf=[]
for r in pq.read_table(SRC+'seg.parquet').to_pylist():
    c=r['class'];sub=r['subtype']
    if sub=='rail': c='rail'
    elif c not in keep: continue
    g=wkb.loads(r['geometry'])
    if c in('residential','unclassified','living_street') and not urb.intersects(g): continue
    nm=(r['names'] or {}).get('primary')
    p={'c':c}
    if nm and c not in('residential','unclassified','living_street'): p['n']=nm
    rf.append(feat(g.simplify(.00002),p))
json.dump({'type':'FeatureCollection','features':rf},open(OUT+'roads.json','w'),separators=(',',':'))
print('roads',len(rf))
wf=[];clip=box(37.9,38.1,38.8,38.6)
for r in pq.read_table(SRC+'water.parquet').to_pylist():
    if r['subtype'] not in('river','reservoir','lake','water','canal','stream'):continue
    g=wkb.loads(r['geometry']).intersection(clip)
    if g.is_empty:continue
    if g.geom_type in('LineString','MultiLineString') and r['subtype']=='stream' and not (r['names'] or {}).get('primary'):continue
    nm=(r['names'] or {}).get('primary')
    wf.append(feat(g.simplify(.0001),{'s':r['subtype'],**({'n':nm} if nm else {})}))
json.dump({'type':'FeatureCollection','features':wf},open(OUT+'water.json','w'),separators=(',',':'))
print('water',len(wf))
