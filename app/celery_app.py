import os

from celery import Celery
from dotenv import load_dotenv


load_dotenv()
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

celery_app = Celery(
    "adaptivelearnai",
    broker=REDIS_URL,
    include=["app.document_tasks"],
)
celery_app.conf.update(
    task_default_queue="document_processing",
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_concurrency=1,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 21600},
    task_publish_retry=False,
)
