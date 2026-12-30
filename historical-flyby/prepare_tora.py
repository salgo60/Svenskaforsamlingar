"""Generate generalized WGS84 GeoJSON from Riksarkivet TORA CC0 GPKG."""
import sys, json, pathlib, re
import geopandas as gpd
from shapely.geometry import mapping
from shapely.ops import transform
from shapely import make_valid
from pyproj import Transformer
src, target = sys.argv[1:]
out=pathlib.Path(target); out.mkdir(parents=True, exist_ok=True)
layers={'socken_forsamling':'Socknar och församlingar','kommun_stad_koping':'Kommuner, städer och köpingar','fogderi_stad':'Fögderier och städer','kontrakt':'Kontrakt','domsaga_radhusratt':'Domsagor och rådhusrätter','harad_stad_skeppslag':'Härader, städer och skeppslag','tingsratt':'Tingsrätter','lan':'Län','stift':'Stift','hovratt':'Hovrätter'}
def year(x):
    m=re.match(r'^([0-9]{4})',str(x))
    return int(m.group(1)) if m else None
def prop(v):
    return '' if v is None or str(v) in ('nan','NaT','<NA>') else str(v)
def roundtree(obj):
    if isinstance(obj, (tuple,list)): return [roundtree(x) for x in obj]
    return round(obj,5) if isinstance(obj,float) else obj
catalog=[]
for key,label in layers.items():
    df=gpd.read_file(src,layer=key).to_crs(3006)
    wgs=Transformer.from_crs(3006,4326,always_xy=True).transform
    features=[]
    skipped=0; invalid=0
    for _,r in df.iterrows():
        if r.geometry is None or r.geometry.is_empty:
            skipped+=1; continue
        geom=make_valid(r.geometry).simplify(160 if key in ['lan','stift','hovratt'] else 60,preserve_topology=True)
        if geom.geom_type not in ('Polygon','MultiPolygon'):
            from shapely import MultiPolygon
            poly=[g for g in getattr(geom,'geoms',[]) if g.geom_type=='Polygon']
            if not poly: skipped+=1; continue
            geom=MultiPolygon(poly)
        before,after=year(r.get('startDate')),year(r.get('endDate'))
        if before is not None and after is not None and before>after: invalid+=1
        g=transform(wgs,geom); b=list(g.bounds)
        c=g.representative_point()
        ident=prop(r.get('identifier'))
        if not ident: skipped+=1; continue
        meta={'id':ident,'name':prop(r.get('prefLabel')) or ident,'from':before,'to':after,'area':round(r.geometry.area/1e6,3),'source':prop(r.get('source_url')) or 'https://sok.riksarkivet.se/topografi/'+ident,'bbox':roundtree(b),'centroid':roundtree([c.x,c.y])}
        features.append({'type':'Feature','properties':meta,'geometry':{'type':g.geom_type,'coordinates':roundtree(mapping(g)['coordinates'])}})
    payload={'type':'FeatureCollection','features':features}
    (out/(key+'.json')).write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    catalog.append({'id':key,'label':label,'rows':len(features),'units':len({f['properties']['id'] for f in features}),'skipped':skipped,'inverted':invalid})
    print(key,len(features),skipped,invalid,flush=True)
(out/'catalog.json').write_text(json.dumps({'source':'Riksarkivet TORA (CC0)','edition':'2026-12-16','layers':catalog},ensure_ascii=False,indent=2),encoding='utf-8')
