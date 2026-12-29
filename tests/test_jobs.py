import errno
from pathlib import Path
from redis import Redis
import pytest
from app import tasks, retention
from app.worker import ImageWorker
from app.main import Parameters
from pydantic import ValidationError


def test_worker_uses_atomic_claim_and_releases_on_error(monkeypatch):
    from unittest.mock import MagicMock
    from rq import Worker
    from app import scheduling, worker as module

    conn = Redis()
    worker = ImageWorker(['images-'+p for p in scheduling.PRIORITIES],
                         connection=conn, prepare_for_work=False)
    keys = [q.key for q in worker.queues]
    assert tuple(keys) == scheduling.QUEUE_KEYS
    assert scheduling.SLOTS == (1, 1, 2, 1, 2, 3)
    script = MagicMock(return_value=[keys[0].encode(), b'job-id', 0])
    monkeypatch.setattr(scheduling, 'scheduler', lambda connection: script)
    assert worker.queue_class.lpop(keys, None, conn) == (keys[0].encode(), b'job-id')
    script.return_value = [0]
    assert worker.queue_class.lpop(keys, None, conn) is None
    monkeypatch.setattr(module, 'scheduler', lambda connection: script)
    monkeypatch.setattr(Worker, 'execute_job', MagicMock(side_effect=RuntimeError('failed')))
    with pytest.raises(RuntimeError):
        worker.execute_job(MagicMock(id='job-id'), worker.queues[0])
    script.assert_called_with('finish', 'job-id')


def test_retry_only_transient(monkeypatch):
    sleeps = []
    monkeypatch.setattr(tasks.time, 'sleep', sleeps.append)
    def transient():
        if len(sleeps)<2:
            raise OSError(errno.EBUSY, 'locked')
        return 42
    assert tasks.with_retry(transient, 'test') == 42
    assert sleeps == [1,2]
    sleeps.clear()
    def fail():
        raise OSError(errno.ENOSPC, 'disk full')
    with pytest.raises(OSError):
        tasks.with_retry(fail,'test')
    assert not sleeps
    def timeout():
        raise OSError(errno.ETIMEDOUT,'timeout')
    with pytest.raises(OSError):
        tasks.with_retry(timeout,'test')
    assert sleeps == [1,2,4]


def test_invalid_priority_and_path():
    with pytest.raises(ValidationError):
        Parameters(priority='other')
    with pytest.raises(ValueError):
        retention.remove('../tmp')


def test_image_routing_by_position_and_legacy_default(monkeypatch):
    from app import main
    from unittest.mock import MagicMock

    assert main.image_priority({'priority': 'low'}, 1) == 'low'
    params = dict(priority='low', image_priorities=['low', 'high', 'normal', 'high'])
    queues = {level: MagicMock() for level in ('low', 'normal', 'high')}
    redis = MagicMock()
    monkeypatch.setattr(main, 'redis_connection', lambda: redis)
    monkeypatch.setattr(main, 'queue', queues.__getitem__)
    monkeypatch.setattr(main.db, 'execute', MagicMock())
    jobs = [(str(i), main.image_priority(params, i)) for i in range(1, 5)]
    main.enqueue_images('batch', jobs)
    for level, ids in [('high', ['2', '4']), ('normal', ['3']), ('low', ['1'])]:
        calls = queues[level].enqueue_call.call_args_list
        assert [c.kwargs['job_id'] for c in calls] == ids
    redis.pipeline.return_value.__enter__.return_value.execute.assert_called_once()
