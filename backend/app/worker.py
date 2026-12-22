import logging
import time
from collections.abc import Callable

from celery import Celery

from app.runtime import BrokerSettings, Settings, open_workflow
from app.store import RunBusy, RunNotFound, Store, postgres_engine

logger = logging.getLogger(__name__)
celery_app = Celery("agentflow", broker=BrokerSettings().redis_url.get_secret_value())
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_ignore_result=True,
    task_time_limit=660,
    worker_prefetch_multiplier=1,
    worker_concurrency=1,
    broker_connection_timeout=2,
    broker_transport_options={
        "socket_connect_timeout": 2,
        "socket_timeout": 2,
        "visibility_timeout": 900,
    },
    beat_schedule={
        "reconcile-runs": {
            "task": "agentflow.reconcile",
            "schedule": 5.0,
            "options": {"expires": 10},
        }
    },
)


def send_run(run_id: str, generation: int) -> None:
    celery_app.send_task("agentflow.execute", args=[run_id, generation], retry=False)


def publish_pending(
    store: Store, run_id: str | None = None, send: Callable[[str, int], None] = send_run
) -> None:
    for pending_id, generation in store.claim_publications(time.time(), run_id):
        try:
            send(pending_id, generation)
        except Exception:
            # Publication may have reached Redis even if the acknowledgment was lost.
            # The durable lease permits reconciliation without requiring a unique delivery.
            logger.warning("run publication interrupted; reconciliation will retry")


@celery_app.task(name="agentflow.execute")
def execute_job(run_id: str, generation: int) -> None:
    try:
        settings = Settings()  # type: ignore[call-arg]
        with open_workflow(settings) as workflow:
            workflow.execute(run_id, generation)
    except (RunBusy, RunNotFound):
        return
    except Exception:
        # Do not leak task data, connection URIs or provider details in worker logs.
        logger.warning("worker execution interrupted; reconciliation will retry")


@celery_app.task(name="agentflow.reconcile")
def reconcile() -> None:
    try:
        settings = Settings()  # type: ignore[call-arg]
        engine = postgres_engine(settings.database_url.get_secret_value())
        try:
            publish_pending(Store(engine))
        finally:
            engine.dispose()
    except Exception:
        logger.warning("run reconciliation interrupted; later reconciliation will retry")
