import json
import errno
import logging
import os
import socket
from psycopg.types.json import Jsonb
import time
import uuid
from pathlib import Path
from .db import connect, execute
from .config import DATA_DIR
from .processing import transform, ImageProblem

log = logging.getLogger('imagebatch')

def event(**fields):
    log.warning(json.dumps(fields, ensure_ascii=False))

def with_retry(operation, image_id):
    for attempt in range(4):
        try:
            return operation()
        except OSError as exc:
            transient = {errno.EAGAIN, errno.EBUSY, errno.EINTR, errno.ETIMEDOUT,
                         errno.ECONNRESET, errno.ESTALE}
            if attempt == 3 or exc.errno not in transient:
                raise
            event(event='image_retry', image_id=image_id, retry=attempt+1, errno=exc.errno)
            time.sleep(2 ** attempt)


def process_image(image_id):
    worker_id = socket.gethostname()
    with connect() as c:
        record = c.execute('''SELECT images.*,batches.params FROM images JOIN batches
            ON images.batch_id=batches.id WHERE images.id=%s FOR UPDATE OF images''',
            (image_id,)).fetchone()
        if not record or record['status'] not in ('pending', 'queued'):
            return {'skipped': True}
        c.execute("UPDATE images SET status='processing',worker_id=%s,started_at=now() WHERE id=%s",
                  (worker_id, image_id))
    batch_id = str(record['batch_id'])
    event(event='image_started', batch_id=batch_id, image_id=image_id, worker_id=worker_id)
    start = time.perf_counter()
    fmt = record['params']['output_format']
    if fmt == 'SOURCE':
        fmt = record['original_format']
    ext = {'JPEG': '.jpg', 'PNG': '.png', 'WEBP': '.webp'}[fmt]
    folder = DATA_DIR / batch_id / 'results'
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / (image_id + ext)
    temp = folder / (image_id + '.' + uuid.uuid4().hex + '.tmp')
    try:
        def render():
            result = transform(DATA_DIR / record['original_path'], temp, record['params'])
            os.replace(temp, dest)
            return result
        meta = with_retry(render, image_id)
        elapsed = round((time.perf_counter() - start) * 1000)
        execute('''UPDATE images SET status='succeeded',error=NULL,result_path=%s,
            result_format=%s,result_width=%s,result_height=%s,result_bytes=%s,
            encoding=%s,duration_ms=%s,finished_at=now() WHERE id=%s AND status='processing' ''',
            (str(dest.relative_to(DATA_DIR)), meta['result_format'], meta['result_width'],
             meta['result_height'], meta['result_bytes'], Jsonb(meta['encoding']), elapsed, image_id))
        event(event='image_succeeded', batch_id=batch_id, image_id=image_id,
              worker_id=worker_id, duration_ms=elapsed, **meta)
        return {'image_id': image_id, 'ok': True}
    except Exception as e:
        message = str(e) if isinstance(e, ImageProblem) else '处理失败，请检查服务日志'
        elapsed = round((time.perf_counter() - start) * 1000)
        execute("UPDATE images SET status='failed',error=%s,duration_ms=%s,finished_at=now() WHERE id=%s",
                (message, elapsed, image_id))
        event(event='image_failed', batch_id=batch_id, image_id=image_id,
              worker_id=worker_id, duration_ms=elapsed, error=message, exception=type(e).__name__)
        return {'image_id': image_id, 'ok': False}
    finally:
        temp.unlink(missing_ok=True)

def job_failed(job, connection, exc_type, exc_value, traceback):
    # Also covers RQ timeouts and unexpected work-horse failure notifications.
    try:
        image_id = job.args[0]
        execute("""UPDATE images SET status='failed',error=%s,finished_at=now()
            WHERE id=%s AND status NOT IN ('succeeded','failed')""",
            ('后台任务异常结束：' + exc_type.__name__, image_id))
    except Exception:
        log.exception('Could not persist failed-job status')
