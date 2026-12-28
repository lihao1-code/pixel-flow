import pytest
from PIL import Image
from pydantic import ValidationError
from app.main import Parameters
from app.processing import transform, ImageProblem

def test_implicit_original():
    p=Parameters(compression='target',target_kb=198)
    assert p.resize_mode=='original' and not p.allow_downscale and not p.watermark
    with pytest.raises(ValidationError):
        Parameters(allow_downscale=True)

@pytest.mark.parametrize('fmt',['PNG','WEBP','JPEG'])
def test_copy_and_validation(tmp_path,fmt):
    src=tmp_path/'src'
    out=tmp_path/'out'
    Image.new('RGB',(834,262),'red').save(src,format=fmt)
    p=Parameters(compression='target',target_kb=198,output_format=fmt).model_dump()
    meta=transform(src,out,p)
    assert out.read_bytes()==src.read_bytes()
    assert meta['encoding']['attempts']==0
    src.write_bytes(src.read_bytes()[:50])
    with pytest.raises(ImageProblem):
        transform(src,out,p)

@pytest.mark.parametrize('allow,kb,expected',[(False,198,False),(True,198,True),(True,1,False)])
def test_png_fallback(tmp_path,allow,kb,expected):
    src=texture(tmp_path)
    dst=tmp_path/'out'
    p=Parameters(compression='target',target_kb=kb,allow_downscale=allow,output_format='PNG')
    e=transform(src,dst,p.model_dump())['encoding']
    assert e['met']==expected and bool(e['reason'])!=expected
    assert e['attempts']<=7
    with Image.open(dst) as im,Image.open(src) as original:
        assert im.format=='PNG'
        if allow:
            assert 128<=im.width<960 and abs(im.height-im.width*2/3)<=.5
        else:
            assert im.size==original.size and im.tobytes()==original.tobytes()

@pytest.mark.parametrize('fmt',['WEBP','JPEG'])
def test_lossy_fallback(tmp_path,fmt):
    dst=tmp_path/'out'
    p=Parameters(compression='target',target_kb=5,allow_downscale=True,output_format=fmt)
    e=transform(texture(tmp_path),dst,p.model_dump())['encoding']
    assert e['attempts']<=21 and 0<e['reductions']<=6
    assert e['met']==(dst.stat().st_size<=5000)
    with Image.open(dst) as im:
        assert im.format==fmt


def texture(tmp_path):
    import random
    path = tmp_path / 'texture.png'
    im = Image.frombytes('RGBA', (960, 640), random.Random(71).randbytes(960 * 640 * 4))
    im.save(path)
    return path
