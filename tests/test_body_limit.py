import asyncio
import httpx
from fastapi import FastAPI,Request
from app.main import BodyLimitMiddleware
from app import config

def test_chunked_request_is_counted_without_content_length(monkeypatch):
    monkeypatch.setattr(config,'MAX_REQUEST_BYTES',64)
    app=FastAPI();app.add_middleware(BodyLimitMiddleware)
    @app.post('/echo')
    async def echo(request:Request):return {'bytes':len(await request.body())}
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
            async def chunks():
                yield b'a'*32
                yield b'b'*33
            too_large=await c.post('/echo',content=chunks())
            assert too_large.status_code==413
            small=await c.post('/echo',content=b'a'*64)
            assert small.json()=={'bytes':64}
    asyncio.run(check())
