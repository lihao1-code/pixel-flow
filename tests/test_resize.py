import pytest
from PIL import Image
from pydantic import ValidationError
from app.main import Parameters
from app.processing import transform, ImageProblem

@pytest.mark.parametrize('options,size', [
    ({'long_edge':1280}, (1280,853)), ({'long_edge':768}, (768,512)), ({'long_edge':600}, (600,400)),
    ({'resize_mode':'stretch','width':400,'height':400}, (400,400)),
    ({'resize_mode':'stretch','width':960,'height':640}, (960,640))])
def test_dimensions(tmp_path, options, size):
    src, dst = tmp_path/'in.png', tmp_path/'out.png'
    im = Image.new('RGB', (768,512), 'green')
    im.paste('red',(0,0,64,64))
    im.paste('blue',(704,448,768,512))
    im.save(src)
    params = Parameters(**options, output_format='PNG', watermark='').model_dump()
    transform(src, dst, params)
    with Image.open(dst) as output:
        assert output.size == size
        assert output.getpixel((0,0)) == (255,0,0,255)
        assert output.getpixel((size[0]-1,size[1]-1)) == (0,0,255,255)

@pytest.mark.parametrize('w,h', [(None,640),(400,None),(4096,4096),(4097,64),(63,400),(123.4,100)])
def test_limits(tmp_path,w,h):
    options = dict(resize_mode='stretch',width=w,height=h)
    with pytest.raises(ValidationError):
        Parameters(**options)
    src = tmp_path/'in.png'
    Image.new('RGB',(20,20)).save(src)
    with pytest.raises(ImageProblem):
        transform(src,tmp_path/'out.png',options)


@pytest.mark.parametrize('mode', [None, 'long_edge'])
def test_historical_limit(tmp_path,mode):
    src, dst = tmp_path/'old.png', tmp_path/'result.png'
    Image.new('RGB',(768,512)).save(src)
    params = dict(long_edge=1280,output_format='PNG',watermark='')
    if mode: params['resize_mode']=mode
    transform(src,dst,params)
    with Image.open(dst) as im:
        assert im.size==(768,512)

@pytest.mark.parametrize('edge',[0,63,4097,100.5,True])
def test_invalid_long_edge(edge):
    with pytest.raises(ValidationError):
        Parameters(long_edge=edge)

@pytest.mark.parametrize('source,expected', [((512,768),(853,1280)), ((80,80),(1280,1280)), ((1800,1200),(1280,853))])
def test_each_aspect(source,expected):
    from app.processing import target_size
    assert target_size(*source,1280)==expected
