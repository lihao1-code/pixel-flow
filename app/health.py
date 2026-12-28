import sys
import socket
from datetime import datetime, timezone
from .queue import redis_connection

if sys.argv[1] == 'api':
    import urllib.request
    urllib.request.urlopen('http://127.0.0.1:8000/api/health/ready', timeout=4).read()
else:
    from rq import Worker
    conn = redis_connection()
    workers = Worker.all(connection=conn)
    own = next(w for w in workers if w.name == socket.gethostname())
    heartbeat = own.last_heartbeat
    if heartbeat.tzinfo is None:
        heartbeat = heartbeat.replace(tzinfo=timezone.utc)
    assert (datetime.now(timezone.utc) - heartbeat).total_seconds() < 120
