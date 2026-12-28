import asyncio
import logging
import os
import shutil
from uuid import UUID

from . import config, db

HOURS = int(os.getenv('RETENTION_HOURS', '24'))
if HOURS < 0:
    raise ValueError('RETENTION_HOURS must be nonnegative')

# Keep incomplete uploads, queued and active jobs. Lock the parent before deletion.
FINISHED = """b.upload_complete AND NOT EXISTS (
    SELECT 1 FROM images i WHERE i.batch_id=b.id
    AND i.status NOT IN ('succeeded','failed'))"""
EXPIRED = """COALESCE((SELECT max(finished_at) FROM images WHERE batch_id=b.id),
    b.created_at) < now() - %s * interval '1 hour'"""

def remove(batch_id, expired_only=False):
    key = UUID(str(batch_id))
    with db.connect() as conn:
        row = conn.execute('SELECT id FROM batches b WHERE id=%s FOR UPDATE', (key,)).fetchone()
        if not row:
            return 'missing'
        condition = FINISHED + (' AND ' + EXPIRED if expired_only else '')
        args = (key, HOURS) if expired_only else (key,)
        if not conn.execute('SELECT id FROM batches b WHERE id=%s AND ' + condition, args).fetchone():
            return 'busy'
        path = config.DATA_DIR / str(key)
        if path.is_symlink():
            raise ValueError('Unexpected symlink in batch storage')
        conn.execute('DELETE FROM images WHERE batch_id=%s', (key,))
        conn.execute('DELETE FROM batches WHERE id=%s', (key,))
        if path.exists():
            shutil.rmtree(path)
    return 'removed'

def sweep():
    if not HOURS:
        return
    rows = db.rows('SELECT id FROM batches b WHERE ' + FINISHED + ' AND ' + EXPIRED +
                   ' ORDER BY created_at LIMIT 100', (HOURS,))
    for row in rows:
        try:
            remove(row['id'], expired_only=True)
        except Exception:
            logging.exception('Cannot expire batch %s', row['id'])

async def cleanup_loop():
    while True:
        try:
            await asyncio.to_thread(sweep)
        except Exception:
            logging.exception('Retention check failed')
        await asyncio.sleep(300)
