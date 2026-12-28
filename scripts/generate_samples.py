"""Generate original numbered test art, not downloaded photographs."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

PALETTES=[('#164f55','#54b7a0'),('#394e76','#91afcf'),('#854b43','#d9a27e'),
          ('#4f537f','#aaa7cf'),('#456b4d','#a6c9a1'),('#8a663b','#dac18b')]
def font(size):
    options=[os.getenv('FONT_PATH',''),'/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
             'C:/Windows/Fonts/msyh.ttc','C:/Windows/Fonts/arial.ttf']
    for file in options:
        if file and Path(file).is_file():return ImageFont.truetype(file,size)
    return ImageFont.load_default(size=size)

def generate(out,count=6,large=False,resize_demo=False):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    sizes=[(1800,1200),(1600,1000),(1200,1800),(1920,1080),(1600,1600),(1000,600)]
    manifest=[]
    for n in range(1,count+1):
        w,h=(3600,2400) if large else sizes[(n-1)%6]
        fmt='JPEG' if large else ['JPEG','PNG','WEBP'][(n-1)%3]
        if resize_demo: w,h,fmt=768,512,'PNG'
        palette=PALETTES[(n-1)%6]
        im=Image.new('RGB',(w,h),palette[0]);draw=ImageDraw.Draw(im)
        unit=max(1,min(w,h)//12)
        for x in range(-h,w,unit):
            draw.polygon([(x,0),(x+unit//2,0),(x+h,h),(x+h-unit//2,h)],fill=palette[1])
        draw.rounded_rectangle((w*.08,h*.12,w*.92,h*.84),radius=unit,fill=palette[0],outline=palette[1],width=max(2,unit//8))
        draw.text((w*.12,h*.16),'PIXELFLOW / TEST IMAGE',font=font(round(min(w,h)*.028)),fill='#dbede3')
        draw.text((w*.12,h*.28),f'{n:02d}',font=font(round(min(w,h)*.34)),fill='#f2f3d7')
        draw.text((w*.12,h*.74),f'SAMPLE {n:02d}  |  {w} x {h}  |  {fmt}',font=font(round(min(w,h)*.024)),fill='#c8e3d2')
        draw.rectangle((0,h*.88,w,h),fill='#123b41')
        draw.text((w*.03,h*.92),'SELF-GENERATED',font=font(round(min(w,h)*.018)),fill='#92bbb2')
        if fmt=='PNG':
            im=im.convert('RGBA')
            # A transparent corner gives the alpha-preservation test a real fixture.
            ImageDraw.Draw(im).rectangle((0,0,unit//2,unit//2),fill=(0,0,0,0))
        ext={'JPEG':'.jpg','PNG':'.png','WEBP':'.webp'}[fmt]
        p=out/f'sample-{n:02d}{ext}'
        im.save(p,format=fmt,**({'quality':92} if fmt!='PNG' else {}));im.close()
        manifest.append(dict(name=p.name,width=w,height=h,format=fmt,bytes=p.stat().st_size,
                             sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
    (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    return manifest

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',default='samples');p.add_argument('--count',type=int,default=6);p.add_argument('--resize-demo',action='store_true');p.add_argument('--large',action='store_true');a=p.parse_args()
    print(json.dumps(generate(a.out,a.count,a.large,a.resize_demo),ensure_ascii=False,indent=2))
