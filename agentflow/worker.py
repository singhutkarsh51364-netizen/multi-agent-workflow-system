"""The Celery worker. Start it with: celery -A agentflow.worker worker"""

from celery import Celery

from agentflow.config import get_settings
from agentflow.service import execute_run

app = Celery("agentflow", broker=get_settings().redis_url)
app.conf.update(
    task_ignore_result=True,  # results live in the database
    worker_prefetch_multiplier=1,  # runs are long, so don't let one worker hoard them
    broker_connection_retry_on_startup=True,
)


@app.task(name="agentflow.run_workflow")
def run_workflow(run_id: str) -> None:
    execute_run(run_id)
