"""Generate bounded, high-resolution historical Stockholm XYZ tiles from the CC-BY WMS sources.
Prefer a single non-tiled map request; fall back to the observed 256px native EPSG:3011 grid.
Perform one-time, sequential fetching with a small delay; never crawl outside the published crop.
"""
import io, json, math, pathlib, sys, time, urllib.parse, urllib.request
from PIL import Image, ImageStat
import numpy as np
from rasterio.transform import from_bounds
from rasterio.warp import reproject, transform_bounds, Resampling

root = pathlib.Path(sys.argv[1])
original = json.loads((root / 'catalog.json').read_text())
out = root / 'hd'
out.mkdir(parents=True, exist_ok=True)
LIMIT = 20037508.342789244
UA = 'Svenskaforsamlingar historical map audit (https://github.com/salgo60/Svenskaforsamlingar/issues/153)'
def image_request(record, bbox, size, tiled):
    q = urllib.parse.urlencode(dict(SERVICE='WMS',VERSION='1.1.1',REQUEST='GetMap',
        FORMAT='image/png',TRANSPARENT='true',TILED=str(tiled).lower(),WIDTH=size,HEIGHT=size,
        SRS=record['crs'],STYLES='',BBOX=','.join(format(x,'.12g') for x in bbox)))
    url=record['endpoint']+'?'+q
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':UA}),timeout=35) as res:
        raw=res.read(80*1024*1024)
    im=Image.open(io.BytesIO(raw)).convert('RGBA')
    if im.size!=(size,size):
        raise ValueError(f'Unexpected dimensions {im.size}, expected {size}')
    return im

def details(im):
    # A true large image must contain detail beyond a bicubic expansion of the old-size view.
    small=im.convert('RGB').resize((256,256),Image.Resampling.LANCZOS)
    enlarged=np.asarray(small.resize(im.size,Image.Resampling.BICUBIC),dtype=np.int16)
    pix=np.asarray(im.convert('RGB'),dtype=np.int16)
    visible=np.asarray(im.getchannel('A'))>200
    diff=np.abs(pix-enlarged)
    return round(float(diff[visible].mean()),3) if visible.any() else 0

def source_image(rec):
    bbox=rec['bbox']
    for size in (4096, 2048):
        try:
            im=image_request(rec,bbox,size,False)
            d=details(im)
            if im.getchannel('A').getbbox() is None or d<1.0 or im.getcolors(3) is not None:
                raise ValueError(f'Insufficient new image detail ({d})')
            print(f"{rec['year']}: non-tiled {size}px, detail delta {d}",flush=True)
            return im,{'method':'WMS non-tiled GetMap','source_pixels':size,'requests':1,'detail_delta':d}
        except Exception as e:
            print(f"{rec['year']}: non-tiled {size}px unavailable: {e}",flush=True)
    # Exact power-of-two native grid geometry observed in Stockholmskällan's client.
    # 16 x 16 for 1885 (the requested quality test case), 8 x 8 for 1934.
    n=16 if int(rec['year'])==1885 else 8
    west,south,east,north=bbox
    sx=(east-west)/n;sy=(north-south)/n
    im=Image.new('RGBA',(n*256,n*256))
    prev=Image.open(root/rec['file']).convert('RGBA')
    alpha=prev.getchannel('A')
    requests=0
    for y in range(n):
        for x in range(n):
            # Include a one-pixel margin around any visible low-resolution coverage.
            l=max(0,math.floor(x*256/n)-1);t=max(0,math.floor(y*256/n)-1)
            r=min(256,math.ceil((x+1)*256/n)+1);b=min(256,math.ceil((y+1)*256/n)+1)
            if alpha.crop((l,t,r,b)).getbbox() is None:
                continue
            tile_bbox=(west+x*sx,north-(y+1)*sy,west+(x+1)*sx,north-y*sy)
            for attempt in range(2):
                try:
                    piece=image_request(rec,tile_bbox,256,True); break
                except Exception:
                    if attempt==1: raise
                    time.sleep(2)
            im.paste(piece,(256*x,256*y))
            requests+=1
            if requests % 16 == 0: print(f"{rec['year']}: {requests} native tiles fetched",flush=True)
            time.sleep(.25)
    d=details(im)
    if im.getchannel('A').getbbox() is None or d<1.0:
        raise ValueError(f'Insufficient new native detail ({d})')
    print(f"{rec['year']}: native mosaic {im.width}px, {requests} images; detail delta {d}",flush=True)
    return im,{'method':'WMS native EPSG:3011 tile mosaic','source_pixels':im.width,'requests':requests,'detail_delta':d}

def pyramid(rec, im, meta):
    arr=np.moveaxis(np.asarray(im),2,0)
    west,south,east,north=rec['bbox']
    native=from_bounds(west,south,east,north,im.width,im.height)
    bbox=transform_bounds(rec['crs'],'EPSG:3857',west,south,east,north,densify_pts=21)
    tile_bounds=list(transform_bounds(rec['crs'],'EPSG:4326',west,south,east,north,densify_pts=21))
    tile_size=512; maxzoom=15 if im.width>=4096 else 14
    count=0
    image_dir=out/str(rec['year'])
    for z in range(7,maxzoom+1):
        dim=2**z; width=2*LIMIT/dim
        x1=max(0,math.floor((bbox[0]+LIMIT)/width)); x2=min(dim-1,math.floor((bbox[2]+LIMIT)/width))
        y1=max(0,math.floor((LIMIT-bbox[3])/width)); y2=min(dim-1,math.floor((LIMIT-bbox[1])/width))
        nx=x2-x1+1;ny=y2-y1+1
        left=-LIMIT+x1*width;right=-LIMIT+(x2+1)*width
        top=LIMIT-y1*width;bottom=LIMIT-(y2+1)*width
        dest=np.zeros((4,ny*tile_size,nx*tile_size),dtype=np.uint8)
        transform=from_bounds(left,bottom,right,top,nx*tile_size,ny*tile_size)
        reproject(arr,dest,src_transform=native,src_crs=rec['crs'],dst_transform=transform,
                  dst_crs='EPSG:3857',resampling=Resampling.bilinear,src_alpha=4,dst_alpha=4)
        for x in range(x1,x2+1):
            for y in range(y1,y2+1):
                tile=dest[:,(y-y1)*tile_size:(y-y1+1)*tile_size,(x-x1)*tile_size:(x-x1+1)*tile_size]
                p=image_dir/str(z)/str(x)/(str(y)+'.png')
                p.parent.mkdir(parents=True,exist_ok=True)
                Image.fromarray(np.moveaxis(tile,0,2),'RGBA').save(p,optimize=False,compress_level=6)
                count+=1
    preview=im.copy();preview.thumbnail((1024,1024),Image.Resampling.LANCZOS)
    preview.save(out/(str(rec['year'])+'.png'),optimize=True)
    return {**rec,**meta,'file':str(rec['year'])+'.png','tiles':f"{rec['year']}/{{z}}/{{x}}/{{y}}.png",
            'tile_bounds':tile_bounds,'minzoom':7,'maxzoom':maxzoom,'tile_size':tile_size,'tile_count':count,
            'source_metres_per_pixel':round((east-west)/im.width,3),
            'modifications':'Genuine high-resolution WMS pixels, reprojected to Web Mercator XYZ; preview downsampled locally; no AI enhancement'}

results=[];errors=[]
for rec in original['maps']:
    try:
        im,meta=source_image(rec)
        results.append(pyramid(rec,im,meta))
        print(f"{rec['year']}: {results[-1]['tile_count']} XYZ tiles",flush=True)
    except Exception as e:
        print(f"{rec['year']}: failed: {e}",flush=True)
        errors.append({'year':rec['year'],'error':str(e)[:500]})
(out/'catalog.json').write_text(json.dumps({'maps':results,'diagnostics':errors},ensure_ascii=False,indent=2))
if not results: raise SystemExit('Neither high-resolution source could be verified')
