from __future__ import annotations

from rq import Connection, Queue, Worker

from core.config import get_settings
from core.logging_utils import configure_logging
from core.redis_client import get_redis


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)

    redis_conn = get_redis()
    queues = [
        Queue(settings.queue_high, connection=redis_conn),
        Queue(settings.queue_default, connection=redis_conn),
    ]

    with Connection(redis_conn):
        worker = Worker(queues)
        worker.work(with_scheduler=True)


if __name__ == "__main__":
    main()
