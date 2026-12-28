import errno
from pathlib import Path
from types import SimpleNamespace
import pytest
from app import tasks, retention
from app.worker import ImageWorker
from app.main import Parameters
from pydantic import ValidationError


def test_rotating_priority_under_continuous_load():
    worker = SimpleNamespace(queues=[SimpleNamespace(name='images-'+p)
                                      for p in ('high', 'normal', 'low')], turn=0)
    turns = []
    for _ in range(18):
        turns.append(worker.queues[0].name)
        ImageWorker.reorder_queues(worker, worker.queues[0])
    assert [turns.count('images-'+p) for p in ('high','normal','low')] == [9,6,3]
    assert all('images-low' in turns[i:i+6] for i in range(13))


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
