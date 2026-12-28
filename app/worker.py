import logging
import socket
from .queue import PRIORITIES, CYCLE
from rq import Worker
from rq.serializers import JSONSerializer
from .queue import queue, redis_connection

class ImageWorker(Worker):
    turn = 0

    def reorder_queues(self, reference_queue):
        # Rotate first choice after each dequeue. Idle queues never block work.
        self.turn = (self.turn + 1) % len(CYCLE)
        first = CYCLE[self.turn]
        # RQ 3.1 passes this separate list to dequeue_any, not self.queues.
        self._ordered_queues = sorted(
            self.queues,
            key=lambda q: (not q.name.endswith('-' + first),
                           PRIORITIES.index(q.name.rsplit('-', 1)[1])),
        )

    @property
    def dequeue_timeout(self):
        # Renew RQ heartbeat frequently even while the queue is empty.
        return 4

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    conn = redis_connection()
    worker = ImageWorker([queue(p) for p in PRIORITIES], connection=conn, name=socket.gethostname(),
                    serializer=JSONSerializer, default_worker_ttl=90, maintenance_interval=15, job_monitoring_interval=4)
    worker.work(with_scheduler=False)
