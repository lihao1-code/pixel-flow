import os
import io
from pathlib import Path
import pytest
from PIL import Image, ImageChops

from app.processing import inspect_image, transform, ImageProblem

def parameters(fmt='WEBP',watermark='云计算 TEST'):
    return dict(long_edge=800,watermark=watermark,output_format=fmt,quality=80)

@pytest.fixture
def source(tmp_path):
    p=tmp_path/'original.png'
    im=Image.new('RGBA',(1200,600),(20,60,80,255));im.putpixel((0,0),(0,0,0,0));im.save(p);im.close()
    return p

@pytest.mark.parametrize('fmt,ext',[('JPEG','jpg'),('PNG','png'),('WEBP','webp')])
def test_actual_decoded_format_and_ratio(source,tmp_path,fmt,ext):
    out=tmp_path/('result.'+ext)
    meta=transform(source,out,parameters(fmt))
    with Image.open(out) as im:
        im.load();assert im.size==(800,400);assert im.format==fmt
    assert meta['result_bytes']==out.stat().st_size

def test_transparency_and_white_background(source,tmp_path):
    for fmt in ('PNG','JPEG'):
        out=tmp_path/(fmt+'.data');transform(source,out,parameters(fmt,''))
        with Image.open(out) as im:
            im.load()
            if fmt=='PNG':assert im.getpixel((0,0))[3]<255
            else:assert min(im.getpixel((0,0)))>100

def test_watermark_changes_actual_pixels(source,tmp_path):
    yes=tmp_path/'yes.png';no=tmp_path/'no.png'
    transform(source,yes,parameters('PNG','中文水印'))
    transform(source,no,parameters('PNG',''))
    with Image.open(yes) as a, Image.open(no) as b:
        diff=ImageChops.difference(a.convert('RGB'),b.convert('RGB')).getbbox()
        assert diff and diff[0]>a.width//2 and diff[1]>a.height//2

def test_extension_is_not_trusted(source):
    with pytest.raises(ImageProblem,match='扩展名'):
        inspect_image(source,'fake.jpg')

def test_valid_png_verification_precedes_exif_metadata(source):
    meta=inspect_image(source,source.name)
    assert meta==dict(original_format='PNG',original_width=1200,original_height=600)

def test_non_image_is_rejected(tmp_path):
    p=tmp_path/'x.png';p.write_bytes(b'not an image')
    with pytest.raises(ImageProblem):inspect_image(p,p.name)

def test_exif_orientation_is_honoured(tmp_path):
    p=tmp_path/'rotated.jpg';im=Image.new('RGB',(120,60),'navy');exif=im.getexif();exif[274]=6;im.save(p,exif=exif);im.close()
    assert inspect_image(p,p.name)['original_width']==60
    out=tmp_path/'fixed.png';transform(p,out,parameters('PNG',''))
    with Image.open(out) as im:assert im.size==(60,120)

def test_small_images_are_not_upscaled(source,tmp_path):
    p=tmp_path/'tiny.png';Image.new('RGB',(20,10),'green').save(p)
    out=tmp_path/'out.png';transform(p,out,parameters('PNG',''))
    with Image.open(out) as im:assert im.size==(20,10)

def test_unreadable_full_image_fails_independently(tmp_path):
    p=tmp_path/'truncated.jpg';im=Image.new('RGB',(1200,600),'navy');b=io.BytesIO();im.save(b,format='JPEG');p.write_bytes(b.getvalue()[:800])
    with pytest.raises(ImageProblem):transform(p,tmp_path/'x.png',parameters('PNG',''))

def test_tiny_image_with_long_watermark_has_clear_error(tmp_path):
    p=tmp_path/'tiny.png';Image.new('RGB',(2,2),'green').save(p)
    with pytest.raises(ImageProblem,match='尺寸过小'):
        transform(p,tmp_path/'x.png',parameters('PNG','水印文字'))
