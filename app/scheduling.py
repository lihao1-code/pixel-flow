"""Atomic, per-worker weighted turns shared through the project's Redis instance."""
import logging
import socket
import time

from rq import Queue
from rq.exceptions import DequeueTimeout

from .config import QUEUE_NAME
from .queue import CYCLE, PRIORITIES, JOB_TIMEOUT

ACTIVE = f'{QUEUE_NAME}:active'
TURNS = f'{QUEUE_NAME}:turns'
QUEUE_KEYS = tuple(Queue.redis_queue_namespace_prefix + QUEUE_NAME + '-' + p for p in PRIORITIES)
# KEYS[1:3] are the actual RQ lists, followed by active job leases and next turns.
SLOTS = tuple(PRIORITIES.index(p) + 1 for p in CYCLE)
LEASE = JOB_TIMEOUT + 60

# No observer can see the last task disappear before its lease exists.
# A finish and an API MULTI/EXEC are also serialized by Redis.
SCHEDULE = """
local now = tonumber(redis.call('TIME')[1])
redis.call('ZREMRANGEBYSCORE', KEYS[4], '-inf', now)
if ARGV[1] == 'finish' then
    redis.call('ZREM', KEYS[4], ARGV[2])
end
if redis.call('EXISTS', KEYS[1], KEYS[2], KEYS[3], KEYS[4]) == 0 then
    return {redis.call('DEL', KEYS[5])}
end
if ARGV[1] == 'finish' then return {0} end

local worker = ARGV[2]
local turn = tonumber(redis.call('HGET', KEYS[5], worker) or '0')
local first = tonumber(ARGV[4 + turn])
local function take(i)
    local id = redis.call('LPOP', KEYS[i])
    if not id then return nil end
    redis.call('ZADD', KEYS[4], now + tonumber(ARGV[3]), id)
    redis.call('HSET', KEYS[5], worker, (turn + 1) % (#ARGV - 3))
    return {KEYS[i], id, turn}
end
local result = take(first)
if result then return result end
for i = 1, 3 do
    if i ~= first then
        result = take(i)
        if result then return result end
    end
end
return {0}
"""


def scheduler(connection):
    script = connection.register_script(SCHEDULE)
    keys = [*QUEUE_KEYS, ACTIVE, TURNS]

    def call(action, identity):
        return script(keys=keys, args=[action, identity, LEASE, *SLOTS])

    return call


class ImageQueue(Queue):
    @classmethod
    def lpop(cls, queue_keys, timeout, connection=None):
        if tuple(queue_keys) != QUEUE_KEYS:
            raise ValueError('Image workers require high, normal and low queues in that order')
        run = scheduler(connection)
        worker = socket.gethostname()
        deadline = time.monotonic() + (timeout or 0)
        while True:
            result = run('take', worker)
            if len(result) == 3:
                key, job_id, turn = result
                logging.info('claimed worker=%s image=%s queue=%s turn=%s',
                             worker, job_id.decode(), key.decode(), turn)
                return key, job_id
            if timeout is None:
                return None
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise DequeueTimeout(timeout, queue_keys)
            # BLPOP on the job lists would bypass the atomic claim above.
            time.sleep(min(.1, remaining))
