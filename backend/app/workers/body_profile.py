"""FORK: the photo analysis job. The database says what is due, so a lost job is picked up again."""

import logging
from uuid import UUID

from app.services.body_profile import due_profiles, run_analysis
from app.workers.db import get_db_session

logger = logging.getLogger(__name__)


async def analyse_body_profile(ctx: dict, user_id: str) -> None:
    db = get_db_session(ctx)
    try:
        status = await run_analysis(db, UUID(user_id))
        logger.info("Body profile analysis: %s", status or "nothing to do")
    finally:
        await db.close()


async def resume_body_profiles(ctx: dict) -> None:
    db = get_db_session(ctx)
    try:
        due = await due_profiles(db)
    finally:
        await db.close()
    for user_id in due:
        await analyse_body_profile(ctx, str(user_id))
