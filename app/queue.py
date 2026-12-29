from redis import Redis
from rq import Queue
from rq.serializers import JSONSerializer
from .config import REDIS_URL, QUEUE_NAME

def redis_connection():
    return Redis.from_url(REDIS_URL, socket_connect_timeout=3, socket_timeout=5)

JOB_TIMEOUT = 180
PRIORITIES = ('high', 'normal', 'low')
CYCLE = ('high', 'high', 'normal', 'high', 'normal', 'low')

def queue(priority='normal'):
    if priority not in PRIORITIES:
        raise ValueError('Invalid priority')
    return Queue(QUEUE_NAME + "-" + priority, connection=redis_connection(), serializer=JSONSerializer,
                 default_timeout=JOB_TIMEOUT)
