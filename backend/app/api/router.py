"""Main API router."""

from fastapi import APIRouter

from app.api.analytics import router as analytics_router
from app.api.auth import router as auth_router
from app.api.body_profile import router as body_profile_router  # FORK
from app.api.families import router as families_router
from app.api.health import router as health_router
from app.api.images import router as images_router
from app.api.items import router as items_router
from app.api.learning import router as learning_router
from app.api.notifications import router as notifications_router
from app.api.outfit_engine import router as outfit_engine_router  # FORK
from app.api.outfits import router as outfits_router
from app.api.pairings import router as pairings_router
from app.api.preferences import router as preferences_router
from app.api.shopping import router as shopping_router  # FORK
from app.api.split import router as split_router
from app.api.store_checks import router as store_checks_router  # FORK
from app.api.tryon import router as tryon_router  # FORK
from app.api.users import router as users_router
from app.api.wardrobe import router as wardrobe_router  # FORK
from app.api.weather import router as weather_router

api_router = APIRouter()

# Include sub-routers
api_router.include_router(health_router, tags=["health"])
api_router.include_router(auth_router)
api_router.include_router(users_router)
api_router.include_router(items_router)
api_router.include_router(split_router)
api_router.include_router(images_router)
api_router.include_router(preferences_router)
api_router.include_router(families_router)
api_router.include_router(weather_router)
api_router.include_router(outfits_router)
api_router.include_router(pairings_router)
api_router.include_router(notifications_router, prefix="/notifications", tags=["notifications"])
api_router.include_router(analytics_router)
api_router.include_router(learning_router)
api_router.include_router(body_profile_router)  # FORK
api_router.include_router(outfit_engine_router)  # FORK: swap, undo a rejection
api_router.include_router(wardrobe_router)  # FORK: occasions, wash rules, laundry
api_router.include_router(shopping_router)  # FORK: gap report, reuse, essentials, stores
api_router.include_router(store_checks_router)  # FORK: in-store check
api_router.include_router(tryon_router)  # FORK: see it on me
