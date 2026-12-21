"""Optional LLM step (spec §5 step 5): re-order the rules' outfits and say why in one sentence.

Garment facts only. No measurements, palette or profile, so the class is `garment`.
"""

import asyncio
import json
import logging
import re
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.config import get_settings
from app.models.user import User
from app.services.ai_privacy import (
    PrivacyClass,
    client_options,
    endpoints_for,
    is_cloud_model,
    is_local_url,
)
from app.services.ai_service import AIEndpointConfig, AIService
from app.services.outfit_engine.context import EngineContext
from app.services.outfit_engine.score import ScoredOutfit, day_temperature, describe

logger = logging.getLogger(__name__)

PROBE_TIMEOUT_S = 2
TIME_LIMIT_S = 25
MAX_WHY = 240
RETRY = "That was not valid. Return only the JSON object, with no other text."


@dataclass(frozen=True)
class Reranked:
    outfits: list[ScoredOutfit]
    why: dict[int, str]  # position in `outfits` -> sentence
    engine: str  # "local", "cloud" or "rules"
    model: str | None = None


class _Choice(BaseModel):
    option: int
    why: str = Field(min_length=1)

    @field_validator("why")
    @classmethod
    def _one_line(cls, value: str) -> str:
        return " ".join(value.split())[:MAX_WHY]


class _Answer(BaseModel):
    ranking: list[_Choice] = Field(min_length=1)


# Asks for little text: a local 14B model writes about 15 tokens a second, and loading it first
# takes another 10 seconds of TIME_LIMIT_S.
def _prompt(outfits: list[ScoredOutfit], context: EngineContext) -> str:
    options = []
    for number, outfit in enumerate(outfits, 1):
        pieces = []
        for item in outfit.items:
            extras = [x for x in (item.material, item.pattern, item.formality) if x]
            pieces.append(describe(item) + (f" ({', '.join(extras)})" if extras else ""))
        options.append(f"{number}. {'; '.join(pieces)}")
    return (
        f"You are a menswear stylist. Occasion: {context.occasion.name}. "
        f"Weather: {round(day_temperature(context))} °C, {context.weather.condition}.\n"
        "Pick the best three, best first. For each, say in at most 12 words why it works, about "
        "its colours, texture or occasion. Mention only pieces that are listed.\n\n"
        + "\n".join(options)
        + '\n\nAnswer with JSON only: {"ranking": [{"option": 1, "why": "..."}]}'
    )


def parse_answer(content: str, count: int) -> dict[int, str] | None:
    """Option index -> sentence, best first, or None when the answer cannot be used."""
    match = re.search(r"\{.*\}", content, re.DOTALL)
    if not match:
        return None
    try:
        answer = _Answer.model_validate(json.loads(match.group()))
    except (json.JSONDecodeError, ValidationError):
        return None
    ranking: dict[int, str] = {}
    for choice in answer.ranking:
        if 1 <= choice.option <= count:
            ranking.setdefault(choice.option - 1, choice.why)
    return ranking or None


async def _answers(endpoint: AIEndpointConfig) -> bool:
    try:
        async with httpx.AsyncClient(
            timeout=PROBE_TIMEOUT_S, **client_options(PrivacyClass.garment)
        ) as client:
            return (await client.get(f"{endpoint.url}/models")).status_code < 500
    except httpx.HTTPError:
        return False


async def _awake_service(user: User) -> AIService:
    """An AIService limited to the endpoints that answer now. It may have none."""
    preferences = user.preferences
    service = AIService(endpoints=preferences.ai_endpoints if preferences else None)
    endpoints = endpoints_for(PrivacyClass.garment, service._endpoints, vision=False)
    up = await asyncio.gather(*(_answers(endpoint) for endpoint in endpoints))
    service._endpoints = [endpoint for endpoint, ok in zip(endpoints, up, strict=True) if ok]
    return service


async def ai_awake(user: User) -> bool:
    """Whether re-ranking could use the AI now. With the AI off there is nothing to wait for."""
    if not get_settings().effective_ai_text_enabled:
        return True
    try:
        return bool((await _awake_service(user))._endpoints)
    except Exception as e:
        logger.info(f"No AI to wait for: {e}")
        return True


async def _ask(outfits: list[ScoredOutfit], context: EngineContext, user: User) -> Reranked | None:
    service = await _awake_service(user)
    if not service._endpoints:
        logger.info("No AI endpoint answers, keeping the rules order")
        return None

    prompt = _prompt(outfits, context)
    for attempt in range(2):
        result = await service.generate_text(
            prompt if attempt == 0 else f"{prompt}\n\n{RETRY}",
            return_metadata=True,
            privacy_class=PrivacyClass.garment,
        )
        ranking = parse_answer(result.content, len(outfits))
        if ranking is None:
            continue
        order = [*ranking, *(i for i in range(len(outfits)) if i not in ranking)]
        used = next(e for e in service._endpoints if e.name == result.endpoint)
        return Reranked(
            outfits=[outfits[i] for i in order],
            why={position: ranking[i] for position, i in enumerate(order) if i in ranking},
            engine="local"
            if is_local_url(used.url) and not is_cloud_model(used.text_model)
            else "cloud",
            model=result.model,
        )
    logger.warning("The AI gave no usable ranking twice, keeping the rules order")
    return None


async def rerank(outfits: list[ScoredOutfit], context: EngineContext, user: User) -> Reranked:
    """Never raises: whatever goes wrong, the rules' own order is the answer."""
    by_rules = Reranked(outfits=outfits, why={}, engine="rules")
    if not outfits or not get_settings().effective_ai_text_enabled:
        return by_rules
    try:
        return await asyncio.wait_for(_ask(outfits, context, user), TIME_LIMIT_S) or by_rules
    except TimeoutError:
        logger.warning(f"The AI took over {TIME_LIMIT_S} s, keeping the rules order")
    except Exception as e:
        logger.warning(f"AI re-ranking failed, keeping the rules order: {e}")
    return by_rules
