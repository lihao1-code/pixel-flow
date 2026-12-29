import asyncio
import contextlib
import shutil
from . import retention
import json
import logging
import os
import tempfile
import uuid
import zipfile
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse, FileResponse, StreamingResponse
from fastapi.exceptions import RequestValidationError
from starlette.datastructures import UploadFile
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ValidationError, model_validator
from psycopg.types.json import Jsonb
from . import config, db
from .queue import PRIORITIES, queue, redis_connection
from .processing import inspect_image, ImageProblem, check_dimensions
from .tasks import job_failed

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
log = logging.getLogger('imagebatch.api')

Priority = Literal['high', 'normal', 'low']


class Parameters(BaseModel):
    priority: Priority = 'normal'
    image_priorities: list[Priority] | None = Field(default=None, min_length=1, max_length=config.MAX_FILES)
    compression: Literal['quality', 'target'] = 'quality'
    target_kb: int | None = Field(default=None, strict=True, ge=1, le=20000)
    allow_downscale: bool = Field(default=False, strict=True)
    resize_mode: Literal['original', 'target_edge', 'stretch'] = 'target_edge'
    long_edge: int = Field(default=1280, ge=64, le=4096, strict=True)
    width: int | None = Field(default=None, strict=True)
    height: int | None = Field(default=None, strict=True)

    @model_validator(mode='after')
    def validate_dimensions(self):
        if self.allow_downscale and self.compression != 'target':
            raise ValueError('仅目标文件大小模式可允许降低分辨率')
        if self.compression == 'target':
            if not {'long_edge', 'resize_mode'} & self.model_fields_set:
                self.resize_mode = 'original'
            if 'output_format' not in self.model_fields_set:
                self.output_format = 'SOURCE'
            if 'watermark' not in self.model_fields_set:
                self.watermark = ''
        if self.compression == 'target' and self.target_kb is None:
            raise ValueError('请输入每张图片的目标大小')
        if self.compression == 'quality' and self.target_kb is not None:
            raise ValueError('请先选择目标文件大小')
        if self.resize_mode == 'stretch':
            check_dimensions(self.width, self.height)
        elif self.width is not None or self.height is not None:
            raise ValueError('自定义宽高需要选择直接拉伸模式')
        return self

    watermark: str = Field(default='', max_length=40)
    output_format: Literal['JPEG', 'PNG', 'WEBP', 'SOURCE'] = 'WEBP'
    quality: int = Field(default=80, ge=1, le=95)

class BodyLimitMiddleware:
    """Count raw bytes, including multipart overhead, even without Content-Length.

    Spool to disk above 1 MiB; no 100 MiB in-memory body accumulation.
    Reject before the multipart parser and return the same limit as Nginx.
    """
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['method'] not in ('POST', 'PUT', 'PATCH'):
            return await self.app(scope, receive, send)
        headers = dict(scope['headers'])
        try:
            announced = int(headers.get(b'content-length', b'0'))
        except ValueError:
            announced = 0
        if announced > config.MAX_REQUEST_BYTES:
            return await JSONResponse(status_code=413,
                content={'detail': '整个请求不能超过 104857.6 KB（含上传表单开销）'})(scope, receive, send)
        with tempfile.SpooledTemporaryFile(max_size=1024 * 1024) as spool:
            total = 0
            while True:
                msg = await receive()
                if msg['type'] == 'http.disconnect':
                    return
                block = msg.get('body', b'')
                total += len(block)
                if total > config.MAX_REQUEST_BYTES:
                    return await JSONResponse(status_code=413,
                        content={'detail': '整个请求不能超过 104857.6 KB（含上传表单开销）'})(scope, receive, send)
                spool.write(block)
                if not msg.get('more_body', False):
                    break
            spool.seek(0)
            consumed = False
            async def replay():
                nonlocal consumed
                if consumed:
                    return await receive()
                block = spool.read(1024 * 1024)
                more = spool.tell() < total
                if not more:
                    consumed = True
                return {'type': 'http.request', 'body': block, 'more_body': more}
            await self.app(scope, replay, send)

@asynccontextmanager
async def lifespan(app):
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    await run_in_threadpool(db.execute, 'ALTER TABLE batches ADD COLUMN IF NOT EXISTS error TEXT')
    await run_in_threadpool(db.execute, 'ALTER TABLE images ADD COLUMN IF NOT EXISTS encoding JSONB')
    cleaner = asyncio.create_task(retention.cleanup_loop())
    try:
        yield
    finally:
        cleaner.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await cleaner

app = FastAPI(title='PixelFlow', lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(BodyLimitMiddleware)

@app.exception_handler(RequestValidationError)
async def bad_request(request, exc):
    return JSONResponse(status_code=422, content={'detail': '请求参数不正确，请刷新后重试'})

@app.exception_handler(Exception)
async def server_error(request, exc):
    log.exception('request_failed path=%s', request.url.path)
    batch_id = getattr(request.state, 'batch_id', None)
    if batch_id:
        try:
            # Validated files are staged until the entire form has been read.
            if not getattr(request.state, 'publishing', False):
                await run_in_threadpool(db.execute,
                    "UPDATE images SET status='failed',error=%s,finished_at=now() "
                    "WHERE batch_id=%s AND status='pending'", ('上传中断，图片未入队', batch_id))
            await run_in_threadpool(db.execute,
                'UPDATE batches SET upload_complete=true,error=%s WHERE id=%s',
                ('上传处理意外中断，请查看已完成图片并重新提交未完成部分', batch_id))
        except Exception:
            log.exception('Could not persist interrupted upload')
    return JSONResponse(status_code=503, content={'detail': '服务暂不可用，请稍后重试；已有历史不会被删除'})

def clean_name(name):
    name = str(name or '').replace('\\', '/').split('/')[-1]
    name = ''.join(c for c in name if ord(c) >= 32 and c not in '\x7f')
    return name[:160] or '未命名图片'

def public_image(row):
    out = {k: v for k, v in row.items() if k not in ('original_path', 'result_path')}
    out['id'] = str(row['id'])
    out['batch_id'] = str(row['batch_id'])
    out['original_url'] = f"/api/images/{row['id']}/original" if row['original_path'] else None
    out['result_url'] = f"/api/images/{row['id']}/result" if row['status'] == 'succeeded' else None
    return out

def image_priority(params, position):
    # Upload positions start at 1. Legacy batches stored only the batch default.
    levels = params.get('image_priorities')
    return levels[position - 1] if levels else params.get('priority')


def enqueue_images(batch_id, jobs):
    if not jobs:
        return
    # Publish the validated images together. Workers must see the whole mix,
    # even when the first file in the form has low priority.
    try:
        with redis_connection().pipeline(transaction=True) as pipe:
            for level in PRIORITIES:
                target = queue(level)
                for image_id, priority in jobs:
                    if priority == level:
                        target.enqueue_call('app.tasks.process_image', args=(str(image_id),),
                                            job_id=str(image_id), pipeline=pipe,
                                            result_ttl=3600, failure_ttl=86400, on_failure=job_failed)
            pipe.execute()
    except Exception:
        log.exception('batch_enqueue_failed batch_id=%s', batch_id)
        db.execute("UPDATE images SET status='failed',error=%s,finished_at=now() "
                   "WHERE batch_id=%s AND status='pending'", ('任务入队失败，请稍后重新提交', batch_id))
        return
    # A worker may already have started before the transaction reply arrived.
    db.execute("UPDATE images SET status='queued' WHERE batch_id=%s AND status='pending'", (batch_id,))


def batch_data(batch_id):
    batches = db.rows('SELECT * FROM batches WHERE id=%s', (batch_id,))
    if not batches:
        raise HTTPException(404, '批次不存在')
    batch = batches[0]
    records = db.rows('SELECT * FROM images WHERE batch_id=%s ORDER BY position', (batch_id,))
    for record in records:
        record['priority'] = image_priority(batch['params'], record['position'])
    counts = Counter(r['status'] for r in records)
    done = counts['succeeded'] + counts['failed']
    terminal = batch['upload_complete'] and (done == batch['total'] or
        bool(batch.get('error')) and not (counts['pending']+counts['queued']+counts['processing']))
    if batch.get('error'):
        status = 'interrupted'
    elif not batch['upload_complete']:
        status = 'validating'
    elif terminal:
        status = 'succeeded' if not counts['failed'] else 'failed' if not counts['succeeded'] else 'partial'
    elif counts['processing'] or done:
        status = 'processing'
    else:
        status = 'queued'
    return dict(id=str(batch['id']), created_at=batch['created_at'], params=batch['params'],
                total=batch['total'], counts={s: counts[s] for s in ('pending','queued','processing','succeeded','failed')},
                done=done, progress=round(done * 100 / batch['total']), status=status, terminal=terminal,
                error=batch.get('error'), images=[public_image(r) for r in records])

@app.get('/api/health/ready')
def ready():
    db.rows('SELECT id FROM batches LIMIT 1')
    assert redis_connection().ping()
    if not os.access(config.DATA_DIR, os.R_OK | os.W_OK):
        raise HTTPException(503, '图片存储不可读写')
    return {'ok': True}

@app.get('/api/config')
def public_config():
    return dict(max_files=config.MAX_FILES, max_file_bytes=config.MAX_FILE_BYTES,
                max_request_bytes=config.MAX_REQUEST_BYTES, max_pixels=config.MAX_PIXELS)

def confirmed_state(age, state, job_id, active_ids):
    if age is None or not 0 <= age <= 12:
        return 'unknown'
    if state == 'busy' and job_id and active_ids == [job_id]:
        return 'busy'
    if state == 'idle' and not job_id and not active_ids:
        return 'idle'
    return 'unknown'


@app.get('/api/system')
def system():
    from datetime import datetime, timezone
    from rq import Worker
    result = dict(queue_ok=False, workers=[], queued_jobs=None, totals=None,
                  sampled_at=datetime.now(timezone.utc))
    try:
        records = db.rows('''SELECT status, count(*) AS n FROM images
                             WHERE status IN ('succeeded','failed') GROUP BY status''')
        totals = {'succeeded':0, 'failed':0}
        totals.update({r['status']:r['n'] for r in records})
        result['totals'] = totals
        running = db.rows("SELECT id,worker_id,batch_id,original_name FROM images WHERE status='processing'")
        conn = redis_connection()
        depths = {p: queue(p).count for p in PRIORITIES}
        pending = sum(depths.values())
        result.update(queues=depths, retention_hours=retention.HOURS, free_bytes=shutil.disk_usage(config.DATA_DIR).free)
        workers = []
        for worker in Worker.all(connection=conn):
            beat = worker.last_heartbeat
            age = None
            if beat:
                age = (datetime.now(timezone.utc) - beat.astimezone(timezone.utc)).total_seconds() if beat.tzinfo else (
                    datetime.now(timezone.utc) - beat.replace(tzinfo=timezone.utc)).total_seconds()
            active = [r for r in running if r['worker_id']==worker.name]
            current = worker.get_current_job_id()
            state = confirmed_state(age, worker.get_state(), current, [str(r['id']) for r in active])
            workers.append(dict(id=worker.name,state=state,heartbeat=beat,
                                current=active[0] if state=='busy' else None))
        known = {w['id'] for w in workers}
        for name in {r['worker_id'] for r in running} - known:
            if name:
                workers.append(dict(id=name,state='unknown',heartbeat=None,current=None))
        result.update(queue_ok=True,workers=workers,queued_jobs=pending,
                      confirmed_busy=sum(w['state']=='busy' for w in workers))
    except Exception:
        log.warning('Worker snapshot unavailable', exc_info=True)
    return result

@app.post('/api/batches', status_code=202)
async def create_batch(request: Request):
    if 'multipart/form-data' not in request.headers.get('content-type', ''):
        raise HTTPException(415, '请通过图片上传表单提交')
    try:
        form = await request.form(max_files=config.MAX_FILES + 1, max_fields=8)
    except Exception:
        raise HTTPException(422, '上传表单无效；每批最多 20 张图片') from None
    async with request.form() as form:
        files = form.getlist('files')
        if not files or len(files) > config.MAX_FILES or any(not isinstance(f, UploadFile) for f in files):
            raise HTTPException(422, '每批请选择 1 至 20 张图片')
        try:
            params = Parameters.model_validate_json(str(form.get('params', '{}'))).model_dump(exclude_none=True)
            if 'image_priorities' in params and len(params['image_priorities']) != len(files):
                raise HTTPException(422, '单图优先级数量必须与上传图片数量一致')
            if params['compression'] == 'target':
                params.pop('quality', None)
            if params['resize_mode'] != 'target_edge':
                params.pop('long_edge')
        except ValidationError as exc:
            error = exc.errors()[0]
            field = next(iter(error['loc']), '')
            hint = {'image_priorities': '每张图片的优先级必须为 high、normal 或 low',
                    'priority': '默认优先级无效', 'target_kb': '单张目标大小须为 1–20000 KB 的整数', 'compression': '压缩方式无效', 'width': '请填写整数宽度', 'height': '请填写整数高度',
                    'resize_mode': '请选择保持原始尺寸、等比缩放或自定义宽高',
                    'long_edge': '目标长边须为 64–4096 的整数',
                    'watermark': '水印最多 40 字', 'quality': '质量范围为 1–95',
                    'output_format': '请选择跟随原图、JPEG、PNG 或 WEBP'}
            detail = str(error.get('ctx', {}).get('error') or hint.get(field, '处理参数无效'))
            raise HTTPException(422, detail) from None
        batch_id = uuid.uuid4()
        db.execute('INSERT INTO batches(id,params,total) VALUES(%s,%s,%s)',
                   (batch_id, Jsonb(params), len(files)))
        request.state.batch_id = str(batch_id)
        folder = config.DATA_DIR / str(batch_id) / 'originals'
        folder.mkdir(parents=True, exist_ok=True)
        jobs = []
        for index, upload in enumerate(files, 1):
            image_id = uuid.uuid4()
            name = clean_name(upload.filename)
            path = folder / (str(image_id) + '.bin')
            meta = dict(original_format=None, original_width=None, original_height=None)
            error = None
            size = upload.size or 0
            try:
                if size > config.MAX_FILE_BYTES:
                    raise ImageProblem('单张图片不能超过 10485.76 KB')
                count = 0
                with path.open('wb') as out:
                    while block := await upload.read(1024 * 1024):
                        count += len(block)
                        if count > config.MAX_FILE_BYTES:
                            raise ImageProblem('单张图片不能超过 10485.76 KB')
                        out.write(block)
                size = count
                if not size:
                    raise ImageProblem('图片文件为空')
                meta = await run_in_threadpool(inspect_image, path, name)
            except ImageProblem as e:
                error = str(e)
                path.unlink(missing_ok=True)
            status = 'failed' if error else 'pending'
            db.execute('''INSERT INTO images(id,batch_id,position,original_name,status,error,
                original_path,original_format,original_width,original_height,original_bytes,finished_at)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,CASE WHEN %s THEN now() ELSE NULL END)''',
                (image_id, batch_id, index, name, status, error,
                 str(path.relative_to(config.DATA_DIR)) if not error else None,
                 meta['original_format'], meta['original_width'], meta['original_height'], size, bool(error)))
            level = image_priority(params, index)
            if not error:
                jobs.append((image_id, level))
            log.info(json.dumps(dict(event='image_submitted', batch_id=str(batch_id),
                         image_id=str(image_id), priority=level, status=status, error=error), ensure_ascii=False))
        request.state.publishing = True
        await run_in_threadpool(enqueue_images, batch_id, jobs)
        db.execute('UPDATE batches SET upload_complete=true WHERE id=%s', (batch_id,))
        return await run_in_threadpool(batch_data, batch_id)

@app.get('/api/batches')
def history(page: int = 1):
    if not 1 <= page <= 10000:
        raise HTTPException(422, '页码无效')
    records = db.rows('''SELECT b.*,count(i.id) FILTER(WHERE i.status='succeeded') AS succeeded,
        count(i.id) FILTER(WHERE i.status='failed') AS failed
        FROM batches b LEFT JOIN images i ON i.batch_id=b.id GROUP BY b.id
        ORDER BY b.created_at DESC LIMIT 20 OFFSET %s''', ((page - 1) * 20,))
    for r in records:
        r['id'] = str(r['id'])
    count = db.rows('SELECT count(*) AS n FROM batches')[0]['n']
    return {'items': records, 'total': count, 'page': page, 'page_size': 20}

@app.delete('/api/batches/{batch_id}')
def delete_batch(batch_id: uuid.UUID):
    status = retention.remove(batch_id)
    if status == 'missing':
        raise HTTPException(404, '批次不存在或已过期')
    if status == 'busy':
        raise HTTPException(409, '批次尚未结束，请稍后再删除')
    return {'removed': True}


@app.get('/api/batches/{batch_id}')
def get_batch(batch_id: uuid.UUID):
    return batch_data(batch_id)

@app.get('/api/images/{image_id}/{kind}')
def image_file(image_id: uuid.UUID, kind: Literal['original','result'], download: bool = False):
    records = db.rows('SELECT * FROM images WHERE id=%s', (image_id,))
    if not records:
        raise HTTPException(404, '图片不存在')
    r = records[0]
    key = 'original' if kind == 'original' else 'result'
    relative = r[key + '_path']
    if not relative or key == 'result' and r['status'] != 'succeeded':
        raise HTTPException(404, '该图片暂无可用文件')
    path = config.DATA_DIR / relative
    if not path.is_file():
        raise HTTPException(404, '图片文件不可访问，请检查命名卷')
    fmt = r[key + '_format']
    extension = {'JPEG': '.jpg', 'PNG': '.png', 'WEBP': '.webp'}[fmt]
    filename = str(image_id) + extension
    return FileResponse(path, media_type='image/' + ('jpeg' if fmt == 'JPEG' else fmt.lower()),
                        filename=filename, content_disposition_type='attachment' if download else 'inline',
                        headers={'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store'})

@app.get('/api/batches/{batch_id}/download')
def download_zip(batch_id: uuid.UUID):
    data = batch_data(batch_id)
    if not data['terminal']:
        raise HTTPException(409, '本批仍在处理中，请完成后打包')
    success = db.rows("SELECT * FROM images WHERE batch_id=%s AND status='succeeded' ORDER BY position", (batch_id,))
    if not success:
        raise HTTPException(409, '本批没有成功图片可以下载')
    archive = tempfile.SpooledTemporaryFile(max_size=4 * 1024 * 1024)
    try:
        with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_STORED) as z:
            for r in success:
                path = config.DATA_DIR / r['result_path']
                if not path.is_file():
                    raise HTTPException(404, '部分结果文件不可访问，请检查命名卷')
                # UUID prevents name collisions and traversal inside the archive.
                z.write(path, f"{r['position']:02d}_{r['id']}{path.suffix}")
            manifest = dict(batch_id=str(batch_id), params=data['params'],
                images=[dict(id=r['id'], name=r['original_name'], priority=r['priority'], status=r['status'], error=r['error'])
                        for r in data['images']])
            z.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
        archive.seek(0)
    except Exception:
        archive.close()
        raise
    def chunks():
        try:
            while block := archive.read(1024 * 1024):
                yield block
        finally:
            archive.close()
    return StreamingResponse(chunks(), media_type='application/zip',
        headers={'Content-Disposition': f'attachment; filename="batch-{batch_id}.zip"', 'Cache-Control': 'no-store'})
