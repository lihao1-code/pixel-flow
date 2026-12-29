"""Run inside the API container of an empty, isolated Compose project."""
import io
import json
import sys
import time
from collections import Counter, defaultdict

import httpx
from PIL import Image, ImageDraw

from app import db
from app.queue import queue

LEVELS = ('high', 'normal', 'low')
EXPECTED = ['high', 'high', 'normal', 'high', 'normal', 'low']


def depths():
    return {name: queue(name).count for name in LEVELS}


def seed():
    assert not db.rows('SELECT id FROM batches LIMIT 1'), 'Use an empty test database'
    assert not any(depths().values())
    with httpx.Client(base_url='http://nginx', timeout=60, trust_env=False) as client:
        for level in reversed(LEVELS):
            files = []
            for n in range(20):
                name = f'{level}-{n:02d}'
                with Image.new('RGB', (960, 640), 'teal') as image:
                    ImageDraw.Draw(image).text((30, 30), name, font_size=48)
                    buf = io.BytesIO()
                    image.save(buf, 'PNG')
                files.append(('files', (name + '.png', buf.getvalue(), 'image/png')))
            params = dict(priority=level, long_edge=1280, output_format='WEBP')
            response = client.post('/api/batches', files=files, data={'params': json.dumps(params)})
            response.raise_for_status()
            print(level, response.json()['id'])
    print('Redis before:', depths())
    assert depths() == dict.fromkeys(LEVELS, 20), 'Seed before starting workers'


def verify():
    for _ in range(240):
        rows = db.rows("""SELECT i.id, i.worker_id, i.started_at, i.status, i.duration_ms,
                          COALESCE(b.params->'image_priorities'->>(i.position - 1),
                                   b.params->>'priority') AS level FROM images i
                          JOIN batches b ON b.id=i.batch_id ORDER BY i.started_at""")
        if len(rows) == 60 and all(r['status'] in ('succeeded', 'failed') for r in rows):
            break
        time.sleep(.5)
    assert len(rows) == 60 and all(r['status'] == 'succeeded' for r in rows)
    assert not any(depths().values())
    by_worker = defaultdict(list)
    for r in rows:
        by_worker[r['worker_id']].append(r['level'])
        print('TRACE', r['worker_id'], r['id'], r['level'], r['started_at'].isoformat(), r['duration_ms'])
    assert len(by_worker) == 2
    for worker, seq in by_worker.items():
        print(worker, len(seq), dict(Counter(seq)), ''.join(x[0].upper() for x in seq))
    # Compare each worker independently. Once a queue is empty fallback is expected.
    # Check the first 24 starts only, well before 20 high jobs can be taken.
    sample = defaultdict(list)
    for r in rows[:24]:
        sample[r['worker_id']].append(r['level'])
    print('First 24:', dict(Counter(r['level'] for r in rows[:24])))
    assert len(sample) == 2
    for seq in sample.values():
        assert len(seq) >= 6 and seq == (EXPECTED * 4)[:len(seq)], seq
    for seq in by_worker.values():
        assert seq[:12] == EXPECTED * 2, seq
    print('PASS: both workers followed two weighted cycles and all 60 images succeeded')


if __name__ == '__main__':
    {'seed': seed, 'verify': verify}[sys.argv[1]]()
