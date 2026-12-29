"""Exercise Nginx, API, workers, storage and deletion on a test instance."""
import io
import json
import sys
import time
import zipfile

import httpx
from PIL import Image

url = sys.argv[1] if len(sys.argv)>1 else 'http://127.0.0.1:8088'
with httpx.Client(base_url=url, timeout=30, trust_env=False) as client:
    assert client.get('/api/health/ready').json()['ok']
    metrics = client.get('/api/system').json()
    assert set(metrics['queues']) == {'high','normal','low'}
    for priority in ('normal','low','high'):
        files = []
        for fmt in ('PNG','JPEG','WEBP'):
            buf = io.BytesIO()
            Image.new('RGB',(720,480),'seagreen').save(buf,format=fmt)
            files.append(('files',('test.'+fmt.lower(),buf.getvalue())))
        files.append(('files',('broken.png',b'bad')))
        params = dict(priority=priority, long_edge=600, resize_mode='target_edge',
                      compression='target',target_kb=100,output_format='WEBP')
        response = client.post('/api/batches',files=files,data={'params':json.dumps(params)})
        response.raise_for_status()
        path = '/api/batches/'+response.json()['id']
        for _ in range(120):
            batch = client.get(path).json()
            if batch['terminal']:
                break
            time.sleep(.5)
        assert batch['counts']['succeeded']==3 and batch['counts']['failed']==1, batch
        assert batch['params']['priority']==priority
        print(priority, batch['id'], [i['worker_id'] for i in batch['images']])
        with zipfile.ZipFile(io.BytesIO(client.get(path+'/download').content)) as z:
            assert len(z.namelist())==4 and z.testzip() is None
            for im in batch['images'][:3]:
                data=client.get(im['result_url']).content
                image=Image.open(io.BytesIO(data))
                assert image.size==(600,400) and image.format=='WEBP' and len(data)<=100000
                assert data==z.read(next(n for n in z.namelist() if im['id'] in n))
        assert client.delete(path).status_code==200
        assert client.get(path).status_code==404
        assert client.get(batch['images'][0]['result_url']).status_code==404
    # Repeated names and a rejected image must not shift later assignments.
    mixed = [files[0], files[-1], files[0], files[0]]
    levels = ['low', 'high', 'high', 'normal']
    for wrong in [levels[:-1], ['bad'] * 4]:
        response = client.post('/api/batches', files=mixed,
                               data={'params': json.dumps({'image_priorities': wrong})})
        assert response.status_code == 422
    response = client.post('/api/batches', files=mixed,
                           data={'params': json.dumps({'image_priorities': levels})})
    response.raise_for_status()
    path = '/api/batches/' + response.json()['id']
    for _ in range(120):
        batch = client.get(path).json()
        if batch['terminal']:
            break
        time.sleep(.5)
    assert batch['terminal'] and batch['counts']['succeeded'] == 3
    assert [im['priority'] for im in batch['images']] == levels
    assert batch['images'][1]['status'] == 'failed' and not batch['images'][1]['worker_id']
    with zipfile.ZipFile(io.BytesIO(client.get(path+'/download').content)) as archive:
        assert [im['priority'] for im in json.loads(archive.read('manifest.json'))['images']] == levels
    assert client.delete(path).status_code == 200
    print('PASS')
