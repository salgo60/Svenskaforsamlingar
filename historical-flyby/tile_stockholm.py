"""Reproject the verified licensed WMS extracts into an XYZ Web Mercator tile pyramid."""
import math, json, pathlib, sys
import numpy as np
from PIL import Image
from rasterio.transform import from_bounds
from rasterio.warp import reproject, transform_bounds, Resampling
root=pathlib.Path(sys.argv[1])
catalog=json.loads((root/'catalog.json').read_text())
limit=20037508.342789244
for rec in catalog['maps']:
    src=np.array(Image.open(root/rec['file']).convert('RGBA'))
    west,south,east,north=rec['bbox']
    native=from_bounds(west,south,east,north,src.shape[1],src.shape[0])
    bbox=transform_bounds(rec['crs'],'EPSG:3857',west,south,east,north,densify_pts=21)
    rec['tile_bounds']=list(transform_bounds(rec['crs'],'EPSG:4326',west,south,east,north,densify_pts=21))
    rec['minzoom']=7
    rec['maxzoom']=13
    rec['tiles']=f"{rec['year']}/{{z}}/{{x}}/{{y}}.png"
    count=0
    for z in range(rec['minzoom'],rec['maxzoom']+1):
        dim=2**z
        width=2*limit/dim
        x1=max(0,math.floor((bbox[0]+limit)/width)); x2=min(dim-1,math.floor((bbox[2]+limit)/width))
        y1=max(0,math.floor((limit-bbox[3])/width)); y2=min(dim-1,math.floor((limit-bbox[1])/width))
        for x in range(x1,x2+1):
            for y in range(y1,y2+1):
                tx=-limit+x*width; ty=limit-y*width
                dest=np.zeros((4,256,256),dtype=np.uint8)
                for k in range(4):
                    reproject(src[:,:,k],dest[k],src_transform=native,src_crs=rec['crs'],dst_transform=from_bounds(tx,ty-width,tx+width,ty,256,256),dst_crs='EPSG:3857',resampling=Resampling.bilinear)
                p=root/str(rec['year'])/str(z)/str(x)/(str(y)+'.png')
                p.parent.mkdir(parents=True,exist_ok=True)
                Image.fromarray(np.moveaxis(dest,0,2),'RGBA').save(p,optimize=True)
                count+=1
    rec['tile_count']=count
    rec['modifications']='Fixed geographic WMS crop; reprojected from EPSG:3011 to EPSG:3857 XYZ tiles'
    print(rec['year'],count,'tiles',flush=True)
(root/'catalog.json').write_text(json.dumps(catalog,ensure_ascii=False,indent=2))
