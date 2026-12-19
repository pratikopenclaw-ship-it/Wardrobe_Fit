"""FORK: swap an item of a suggested outfit, and take back a rejection (spec §5)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.outfits import OutfitResponse, get_outfit_awaiting_response, outfit_to_response
from app.database import DbSession
from app.models.outfit import OutfitStatus
from app.models.user import User
from app.services.outfit_engine.service import NoSwapLeftError, forget_rejection, swap
from app.services.recommendation_service import RecommendationService
from app.services.suggestion_cache import clear_suggestions
from app.utils.auth import get_current_user
from app.utils.errors import CodedHTTPException, http_error

router = APIRouter(prefix="/outfits", tags=["outfits"])
CurrentUser = Annotated[User, Depends(get_current_user)]


class SwapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: UUID
    # Items already tried in this place, so that tapping again moves on.
    exclude_items: list[UUID] = Field(default_factory=list, max_length=200)


@router.post("/{outfit_id}/swap", response_model=OutfitResponse)
async def swap_item(
    outfit_id: UUID, request: SwapRequest, db: DbSession, current_user: CurrentUser
) -> OutfitResponse:
    outfit = await get_outfit_awaiting_response(db, outfit_id, current_user.id)
    if outfit.status in (OutfitStatus.accepted, OutfitStatus.rejected):
        raise CodedHTTPException(
            status.HTTP_409_CONFLICT,
            "OUTFIT_NOT_AWAITING_RESPONSE",
            "Outfit was already accepted or rejected",
        )
    try:
        await swap(
            RecommendationService(db),
            current_user,
            outfit,
            request.item_id,
            request.exclude_items,
        )
    except NoSwapLeftError as e:
        raise http_error(status.HTTP_409_CONFLICT, e, "NO_SWAP_LEFT") from e
    except ValueError as e:
        raise http_error(status.HTTP_400_BAD_REQUEST, e, "INVALID_INPUT") from e
    db.expire(outfit)
    return outfit_to_response(await get_outfit_awaiting_response(db, outfit_id, current_user.id))


@router.delete("/{outfit_id}/rejection", response_model=OutfitResponse)
async def undo_rejection(
    outfit_id: UUID, db: DbSession, current_user: CurrentUser
) -> OutfitResponse:
    outfit = await get_outfit_awaiting_response(db, outfit_id, current_user.id)
    await forget_rejection(db, outfit)
    if outfit.status == OutfitStatus.rejected:
        outfit.status = OutfitStatus.pending
        outfit.responded_at = None
        if outfit.feedback:
            outfit.feedback.accepted = None
    await db.commit()
    await clear_suggestions(current_user.id, outfit.occasion)
    return outfit_to_response(outfit)
