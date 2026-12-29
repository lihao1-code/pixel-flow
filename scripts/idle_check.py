"""Integration check for a private Compose test instance, initially without workers.

Start the two workers when the script prints ARMED. Only our four generated
images are locked. Deadlines and connection context managers release the locks.
"""
from collections import defaultdict
from contextlib import ExitStack
from io import BytesIO
import json
import sys
import time

import httpx
from PIL import Image

from app import db
from app.queue import redis_connection
from app.scheduling import ACTIVE, TURNS, QUEUE_KEYS


def wait_for(predicate, description, seconds=45):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(.04)
    raise TimeoutError(description)


def upload(client, levels):
    buf = BytesIO()
    Image.new('RGB', (480, 320), 'teal').save(buf, 'PNG')
    files = [('files', (f'{level}-{n}.png', buf.getvalue(), 'image/png'))
             for n, level in enumerate(levels)]
    params = {'image_priorities': levels, 'long_edge': 600, 'output_format': 'WEBP'}
    r = client.post('/api/batches', files=files, data={'params': json.dumps(params)})
    r.raise_for_status()
    return r.json()


def check(one_busy=False):
    redis = redis_connection()

    def idle():
        return not redis.exists(*QUEUE_KEYS, ACTIVE, TURNS)

    def held(ids, turn):
        return (set(redis.zrange(ACTIVE, 0, -1)) == {x.encode() for x in ids}
                and sorted(redis.hvals(TURNS)) == [str(turn).encode()] * 2)

    def finish(batch):
        path = '/api/batches/' + batch['id']
        wait_for(lambda: client.get(path).json()['terminal'] and idle(), 'drain and reset')
        images = client.get(path).json()['images']
        assert all(i['status'] == 'succeeded' for i in images)
        sequences = defaultdict(str)
        for item in sorted(images, key=lambda i: i['started_at']):
            sequences[item['worker_id']] += item['priority'][0].upper()
        print(batch['id'], dict(sequences), 'reset=', idle(), flush=True)
        return sequences

    with httpx.Client(base_url='http://nginx', timeout=30, trust_env=False) as client:
        assert idle(), 'Use an isolated instance with workers stopped'
        warm = upload(client, ['normal'] * 4)
        assert warm['counts']['queued'] == 4
        ids = [i['id'] for i in warm['images']]
        mixed = ['low'] * 3 + ['normal'] * 6 + ['high'] * 9
        with ExitStack() as stack:
            locks = []
            for image_id in ids:
                conn = stack.enter_context(db.connect())
                conn.execute('SELECT id FROM images WHERE id=%s FOR UPDATE', (image_id,))
                locks.append(conn)
            print('ARMED', flush=True)
            wait_for(lambda: held(ids[:2], 1), 'both workers must claim their first image')
            assert redis.llen(QUEUE_KEYS[1]) == 2
            locks[0].commit()
            locks[1].commit()
            wait_for(lambda: held(ids[2:], 2), 'both workers must claim a second image')
            assert not redis.exists(*QUEUE_KEYS)
            print('Empty queues, both processing:', redis.hgetall(TURNS), flush=True)
            if one_busy:
                locks[2].commit()
                wait_for(lambda: redis.zcard(ACTIVE) == 1, 'one worker remaining')
                assert sorted(redis.hvals(TURNS)) == [b'2'] * 2
                print('Only one worker busy:', redis.hgetall(TURNS), flush=True)
            ongoing = upload(client, mixed)
            if not one_busy:
                assert held(ids[2:], 2)
                assert [redis.llen(k) for k in QUEUE_KEYS] == [9, 6, 3]
                locks[2].commit()
            wait_for(lambda: redis.llen(QUEUE_KEYS[1]) < 6, 'continuation')
            assert redis.zscore(ACTIVE, ids[3]) is not None
        continued = finish(ongoing)
        assert all(s.startswith('N') for s in continued.values()), continued
        assert client.get('/api/batches/'+warm['id']).json()['counts']['succeeded'] == 4
        # No restart. Both workers should now begin at the first high slot.
        for _ in range(2):
            fresh = finish(upload(client, mixed))
            assert len(fresh) == 2
            assert all(s.startswith('HHNHNL') for s in fresh.values()), fresh
        print('PASS: active work preserves turns; fully idle resets both workers')


if __name__ == '__main__':
    check('--one-busy' in sys.argv)
