# FORK: body profile and its rules
from app.models.body import (
    BodyProfile,
    BodyShapeRule,
    ColorPalette,
    ColorSeasonRule,
    FitRule,
)
from app.models.family import Family, FamilyInvite
from app.models.identity import UserIdentity
from app.models.item import ClothingItem, ItemHistory, ItemImage, WashHistory
from app.models.learning import (
    ItemPairScore,
    OutfitPerformance,
    StyleInsight,
    UserLearningProfile,
)
from app.models.notification import Notification, NotificationSettings
from app.models.outfit import FamilyOutfitRating, Outfit, OutfitItem, UserFeedback
from app.models.preference import UserPreference

# FORK: "find it cheaper online" budget and cache
from app.models.price_search import PriceSearchCache, PriceSearchUsage
from app.models.schedule import Schedule

# FORK: gap report, stores and reuse
from app.models.shopping import Essential, PaletteCategory, ReuseSnooze, Store

# FORK: in-store checks
from app.models.store_check import StoreCheck
from app.models.tryon import TryOnRender
from app.models.user import User

# FORK: occasion, wash and region tables, imported so Alembic and relationships see them
from app.models.wardrobe import (
    ClimateProfile,
    ColorRule,
    OccasionRule,
    RejectedCombination,
    ScoringWeight,
    WardrobeSettings,
    WashRule,
)

__all__ = [
    "Essential",
    "PaletteCategory",
    "ReuseSnooze",
    "Store",
    "StoreCheck",
    "PriceSearchCache",
    "PriceSearchUsage",
    "TryOnRender",
    "Family",
    "FamilyInvite",
    "User",
    "UserIdentity",
    "UserPreference",
    "UserLearningProfile",
    "ItemPairScore",
    "OutfitPerformance",
    "StyleInsight",
    "NotificationSettings",
    "Schedule",
    "ClothingItem",
    "ItemHistory",
    "ItemImage",
    "WashHistory",
    "FamilyOutfitRating",
    "Outfit",
    "OutfitItem",
    "UserFeedback",
    "Notification",
    "BodyProfile",
    "BodyShapeRule",
    "ColorPalette",
    "ColorSeasonRule",
    "FitRule",
    "ClimateProfile",
    "ColorRule",
    "OccasionRule",
    "RejectedCombination",
    "ScoringWeight",
    "WardrobeSettings",
    "WashRule",
]
