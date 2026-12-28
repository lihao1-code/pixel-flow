import pytest
from PIL import Image
from app.processing import transform
from app.main import Parameters, confirmed_state
from pydantic import ValidationError

@pytest.mark.parametrize('fmt',['JPEG','WEBP','PNG'])
@pytest.mark.parametrize('limit',[1,200])
def test_limits_and_pixels(tmp_path,fmt,limit):
    src,dst=tmp_path/'a.png',tmp_path/'out'
    im=Image.effect_noise((512,384),65).convert('RGBA')
    if fmt=='PNG' and limit==200: im=Image.new('RGBA',im.size,'teal')
    im.paste((100,20,10,0),(0,0,20,20))
    im.save(src)
    p=Parameters(long_edge=512,watermark='',compression='target',target_kb=limit,output_format=fmt)
    meta=transform(src,dst,p.model_dump())
    e=meta['encoding']
    assert e['met']==(dst.stat().st_size<=limit*1000)==(limit==200)
    assert bool(e['reason'])!=e['met']
    assert 1<=e['attempts']<=9
    with Image.open(dst) as out:
        assert out.format==fmt and out.size==im.size
        if fmt=='PNG':
            assert out.tobytes()==im.tobytes() and e['attempts']==1
        if fmt=='WEBP':
            assert im.getchannel('A').tobytes()==out.getchannel('A').tobytes()
        if fmt=='JPEG':
            assert min(out.getpixel((0,0)))>200

@pytest.mark.parametrize('limit',[0,1.5,20001,None,True])
def test_target_validation(limit):
    with pytest.raises(ValidationError):
        Parameters(compression='target',target_kb=limit)

@pytest.mark.parametrize('age,state,job,ids,want',[
    (5,'idle',None,[],'idle'),(3,'busy','id',['id'],'busy'),
    (20,'idle',None,[],'unknown'),(None,'busy','id',['id'],'unknown'),
    (1,'busy','id',['other'],'unknown'),(1,'idle',None,['id'],'unknown')])
def test_confirmed_state(age,state,job,ids,want):
    assert confirmed_state(age,state,job,ids)==want
