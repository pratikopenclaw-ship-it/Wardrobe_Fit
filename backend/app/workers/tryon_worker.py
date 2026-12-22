"""FORK: the try-on worker (spec §13 phase 6). The database says what is due, so nothing is lost."""

import logging
from uuid import UUID

from arq import cron

from app.config import get_settings
from app.logging_config import configure_logging
from app.services import tryon
from app.workers.db import close_db, get_db_session, init_db
from app.workers.queues import TRYON_QUEUE
from app.workers.settings import get_redis_settings

logger = logging.getLogger(__name__)


async def render_tryon(ctx: dict, render_id: str) -> None:
    db = get_db_session(ctx)
    try:
        status = await tryon.run(db, UUID(render_id))
        logger.info("Try-on render: %s", status or "nothing to do")
    finally:
        await db.close()


async def resume_tryons(ctx: dict) -> None:
    """Renders that waited for the Mac, and any whose job was lost."""
    db = get_db_session(ctx)
    try:
        due = await tryon.due(db)
    finally:
        await db.close()
    for render_id in due:
        await render_tryon(ctx, str(render_id))


async def startup(ctx: dict) -> None:
    configure_logging(get_settings())
    logger.info("Try-on worker starting up...")
    await init_db(ctx)


async def shutdown(ctx: dict) -> None:
    await close_db(ctx)


class TryOnWorkerSettings:
    """A render takes minutes on the Mac; on arq:tagging it would hold up every tagging job."""

    functions = [render_tryon]
    cron_jobs = [cron(resume_tryons, minute=set(range(1, 60, 5)))]

    on_startup = startup
    on_shutdown = shutdown

    redis_settings = get_redis_settings()

    # The Mac renders one look at a time.
    max_jobs = 1
    # Four garments at a generous time each, plus loading the model.
    job_timeout = 4 * 2 * get_settings().tryon_seconds_per_garment + 600
    # run() records its own failures; the cron picks up anything waiting.
    max_tries = 1
    health_check_interval = 30
    allow_abort_jobs = True

    queue_name = TRYON_QUEUE
