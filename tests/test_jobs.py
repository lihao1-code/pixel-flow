import errno
from pathlib import Path
from redis import Redis
import pytest
from app import tasks, retention
from app.worker import ImageWorker
from app.main import Parameters
from pydantic import ValidationError


def test_rotating_priority_under_continuous_load(monkeypatch):
    # Exercise RQ's dequeue path, not just the configured queue list.
    worker = ImageWorker(['images-high', 'images-normal', 'images-low'],
                         connection=Redis(), prepare_for_work=False)
    for method in ('set_state', 'procline', 'heartbeat', 'run_maintenance_tasks'):
        monkeypatch.setattr(worker, method, lambda *args: None)
    monkeypatch.setattr(worker, 'get_redis_server_version', lambda: (7, 4, 0))
    turns = []

    def take_first(queues, *args, **kwargs):
        turns.append(queues[0].name.split('-')[-1])
        return worker.job_class.create(len, args=([1],), connection=worker.connection), queues[0]

    monkeypatch.setattr(worker.queue_class, 'dequeue_any', staticmethod(take_first))
    for _ in range(18):
        worker.dequeue_job_and_maintain_ttl(timeout=None)
    assert turns == ['high', 'high', 'normal', 'high', 'normal', 'low'] * 3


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
