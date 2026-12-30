"""Generate two CC-BY, fixed-extent map images from identified Stockholmskällan WMS services."""
import sys, pathlib, urllib.parse, urllib.request, json, io
from PIL import Image
out=pathlib.Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
maps = [
    dict(year=1885, date='1885',endpoint='https://kartor.stockholm.se/bios/wms/app/dpmap/cust_sth/utbf/web/WMS_UTBF_1885', source='https://stockholmskallan.stockholm.se/post/8975',credit='Alfred Rudolf Lundgren, Herman Markman · Stockholms stadsarkiv · CC BY',archive='SE/SSA/0234/J 4 A:12'),
    dict(year=1934,date='1917–1934',endpoint='https://kartor2.stockholm.se/bios/wms/app/dpmap/cust_sth/utbf/web/WMS_UTBF_1934',source='https://stockholmskallan.stockholm.se/post/9231',credit='August Emanuel Påhlman, Henning Hellberg · Stockholms stadsarkiv · CC BY',archive='SE/SSA/0234/J 4 B:8'),
]
ok=[]; diagnostics=[]
for record in maps:
    try:
        # A single bounded image for each map, no bulk tile harvesting.
        query=urllib.parse.urlencode(dict(SERVICE='WMS',VERSION='1.1.1',REQUEST='GetMap',FORMAT='image/png',TRANSPARENT='true',TILED='true',WIDTH=256,HEIGHT=256,SRS='EPSG:3011',STYLES='',BBOX='150000,6572500,157500,6580000'))
        url=record['endpoint']+'?'+query
        with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Svenskaforsamlingar historical map audit (https://github.com/salgo60/Svenskaforsamlingar/issues/153)'}),timeout=35) as res:
            content=res.read(16*1024*1024)
            print(record['year'],res.status,res.headers.get('Content-Type'),res.headers.get('Access-Control-Allow-Origin'),len(content),flush=True)
        im=Image.open(io.BytesIO(content)).convert('RGBA')
        if im.size != (256,256) or im.getchannel('A').getbbox() is None or im.getcolors(3) is not None:
            raise ValueError('Image missing, uniform, or unexpected dimensions')
        filename=str(record['year'])+'.png'
        im.save(out/filename,optimize=True)
        record.update({'file':filename,'request':url,'bbox':[150000,6572500,157500,6580000],'crs':'EPSG:3011','license':'CC BY','modifications':'Fixed geographic crop from WMS; corner-georeferenced preview'})
        ok.append(record)
    except Exception as exc:
        print(record['year'],type(exc).__name__,exc,flush=True)
        diagnostics.append({'year':record['year'],'error':str(exc)[:300]})
(out/'catalog.json').write_text(json.dumps({'maps':ok,'diagnostics':diagnostics},ensure_ascii=False,indent=2),encoding='utf-8')
if not ok: print('No map image verified; diagnostics retained.')
