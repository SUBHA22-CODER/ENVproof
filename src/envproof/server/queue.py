"""The Celery application, kept apart so the API can dispatch without importing the engine."""

from __future__ import annotations

import uuid

from celery import Celery

from envproof.server.settings import get_settings

TASK = "envproof.verify"


def _create() -> Celery:
    settings = get_settings()
    app = Celery("envproof", broker=settings.redis_url)
    app.conf.update(
        task_acks_late=True,
        task_reject_on_worker_lost=False,  # the sweep requeues lost runs, with a limit on attempts
        worker_prefetch_multiplier=1,
        task_time_limit=settings.run_timeout + 120,
        task_soft_time_limit=settings.run_timeout,
        task_ignore_result=True,
        broker_connection_retry_on_startup=True,
        broker_transport_options={
            "visibility_timeout": settings.run_timeout + 600,
            "socket_connect_timeout": 3,
            "max_retries": 1,
        },
        beat_schedule={"sweep": {"task": "envproof.sweep", "schedule": 60.0}},
        imports=("envproof.server.worker",),
    )
    return app


celery_app = _create()


def dispatch(run_id: uuid.UUID) -> None:
    celery_app.send_task(TASK, args=[str(run_id)], retry=False)
