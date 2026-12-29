import logging
import socket
from rq import Worker
from rq.serializers import JSONSerializer

from .queue import PRIORITIES, redis_connection
from .scheduling import ImageQueue, scheduler
from .config import QUEUE_NAME


class ImageWorker(Worker):
    queue_class = ImageQueue

    def execute_job(self, job, queue):
        try:
            return super().execute_job(job, queue)
        finally:
            # This runs in the parent after the work horse exits, including failures.
            if scheduler(self.connection)('finish', job.id)[0]:
                logging.info('all queues and workers idle; reset weighted turns')

    @property
    def dequeue_timeout(self):
        # Renew RQ heartbeat frequently even while the queue is empty.
        return 4

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    conn = redis_connection()
    worker = ImageWorker([QUEUE_NAME + '-' + p for p in PRIORITIES], connection=conn, name=socket.gethostname(),
                    serializer=JSONSerializer, default_worker_ttl=90, maintenance_interval=15, job_monitoring_interval=4)
    worker.work(with_scheduler=False)
