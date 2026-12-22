import json, re, collections, pyarrow.parquet as pq, shapely
from shapely import wkb
from shapely.geometry import Polygon, Point
B=json.load(open('/home/user/build/buildings_orig.json'))
O,S=B['o'],B['s']
polys=[]
for a in B['b']:
    co=a[4:];x,y=co[0],co[1];pts=[(x,y)]
    for i in range(2,len(co),2):x+=co[i];y+=co[i+1];pts.append((x,y))
    polys.append(Polygon([(O[0]+px/S,O[1]+py/S) for px,py in pts]))
tree=shapely.STRtree(polys)
def low(s):return s.replace('İ','i').replace('I','ı').lower()
SCH={'elementary_school','high_school','middle_school','preschool','private_school','public_school','school','education','college_university','specialty_school','day_care_preschool','vocational_and_technical_school','medical_school','religious_school','educational_service'}
HLT={'hospital','health_care','doctors_office','dental_clinic','medical_service','medical_service_organization','dialysis_clinic','vision_or_eye_care_clinic','behavioral_or_mental_health_clinic','specialized_medical_facility','specialized_health_care','primary_care_or_general_clinic'}
GOV={'government_office','community_and_government','courthouse','post_office','public_utility','social_or_community_service','community_center'}
WOR={'mosque','muslim_place_of_worship','christian_place_of_worship','church_cathedral','place_of_worship'}
PRK={'park','botanical_garden','dog_park','garden','national_park'}
def cat(t,n,bc):
    n=low(n or '')
    if t in WOR or re.search(r'\bcamii?\b|mescid|kilise|cemevi|sinagog',n):
        return None if re.search(r'sokak|cadde|mahalle|meydan|sendeo|kargo|\.org|durak|market|eczane|kırtasiye|lokanta|yurdu|kuran kurs',n) else 'ibadet'
    if re.search(r'eczane|halı|inşaat|lojman|şehit|meydan|mezarl|yurdu|polisevi|kantin|arkası|mahallesi|ağacı',n):return None
    if re.search(r'okulu|lisesi|ilkokul|ortaokul|anaokul|üniversite|fakülte|yüksekokul|yüksek okul',n):return 'okul'
    if re.search(r'valili|kaymakaml',n):return 'kamu' if re.search(r'müdürl|yardımlaşma|sosyal',n) else 'valilik'
    if re.search(r'belediye|itfaiye|maski|motaş',n) or t in('town_hall','fire_station'):return 'belediye'
    if re.search(r'jandarma|emniyet müd|il emniyet|polis merkez|karakol|asayiş|özel harekat|terörle mücadele|trafik denetleme',n) or t=='police_station':return 'emniyet'
    if t in('driving_school','traffic_school','language_school','music_school','art_school'):return None
    if t in HLT or bc in HLT or re.search(r'hastane|sağlık|aile hekim|\basm\b|tıp merkez|poliklinik|ağız ve diş',n):return 'saglik'
    if t in SCH or bc in SCH or re.search(r'okulu|lisesi|ilkokul|ortaokul|anaokul|üniversite|fakülte|yüksekokul',n):return 'okul'
    if t in GOV or bc in GOV or re.search(r'müdürlü|adliye|vergi dairesi|\bsgk\b|\bptt\b|tapu|nüfus',n):return 'kamu'
    if t in PRK or bc in PRK:return 'park'
    return None
P=pq.read_table('/home/user/geo/places.parquet').to_pylist()
pois=[];bcat={};cnt=collections.Counter()
for r in P:
    if (r.get('confidence') or 0)<.4:continue
    t=(r.get('taxonomy') or {}).get('primary');nm=(r.get('names') or {}).get('primary')
    c=cat(t,nm,r.get('basic_category'))
    if not c:continue
    g=wkb.loads(r['geometry'])
    pois.append({'type':'Feature','properties':{'c':c,'n':nm or ''},'geometry':{'type':'Point','coordinates':[round(g.x,6),round(g.y,6)]}})
    cnt[c]+=1
    if c=='park':continue
    ix=tree.query(g,predicate='within')
    if not len(ix):
        ix=tree.query(g.buffer(0.0004))
        ix=sorted(ix,key=lambda i:polys[i].distance(g))[:1]
    for i in ix:
        i=int(i);
        if polys[i].distance(g)<0.0004 and i not in bcat:bcat[i]=c
# landuse polygons
LU=pq.read_table('/home/user/geo/lu.parquet').to_pylist()
for r in LU:
    c={'school':'okul','kindergarten':'okul','university':'okul','education':'okul','hospital':'saglik'}.get(r['class'])
    if not c:continue
    g=wkb.loads(r['geometry'])
    for i in tree.query(g,predicate='intersects'):
        i=int(i)
        if i not in bcat and g.contains(polys[i].representative_point()):bcat[i]=c
KC={'ibadet':3,'okul':2,'saglik':5,'kamu':9,'emniyet':10,'valilik':11,'belediye':12}
bc=collections.Counter()
for i,a in enumerate(B['b']):
    k,e=divmod(a[1],2)
    if i in bcat:k=KC[bcat[i]]
    elif k==2 or k==5 or k==9:pass
    a[1]=k*2+e;bc[k]+=1
# mosque buildings (OSM k=3) without a worship POI nearby
from shapely.geometry import MultiPoint
wp=[Point(*f['geometry']['coordinates']) for f in pois if f['properties']['c']=='ibadet']
wt=shapely.STRtree(wp) if wp else None
add=0
for i,a in enumerate(B['b']):
    if a[1]//2!=3 or polys[i].area<1.2e-8:continue
    c=polys[i].representative_point()
    if wt is not None and len(wt.query(c.buffer(0.0007))):continue
    pois.append({'type':'Feature','properties':{'c':'ibadet','n':''},'geometry':{'type':'Point','coordinates':[round(c.x,6),round(c.y,6)]}});wp.append(c);wt=shapely.STRtree(wp);add+=1
print('mosque bld pois',add)
json.dump(B,open('/home/user/3city/data/buildings.json','w'),separators=(',',':'))
json.dump({'type':'FeatureCollection','features':pois},open('/home/user/3city/data/poi.json','w'),separators=(',',':'),ensure_ascii=False)
print('poi',cnt);print('bld kinds',sorted(bc.items()))
print([p['properties']['n'] for p in pois if p['properties']['c'] in('valilik','belediye','emniyet')][:60])
