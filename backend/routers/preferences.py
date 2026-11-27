from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.dependencies import database_session, get_current_user, require_csrf
from backend.models import TravelPreference, User
from backend.services.recommendations import ALL_INTERESTS


class SavedFiltersPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_flight_price: float | None = Field(default=None, ge=0)
    max_hotel_nightly_price: float | None = Field(default=None, ge=0)
    min_hotel_rating: float | None = Field(default=None, ge=0, le=5)
    max_stops: int | None = Field(default=None, ge=0, le=4)
    max_duration_minutes: int | None = Field(default=None, ge=15, le=2880)
    preferred_travel_class: Literal["economy", "premium_economy", "business", "first"] | None = None
    hotel_amenities: list[str] = Field(default_factory=list, max_length=12)


class PreferencesUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    travel_styles: list[str] | None = Field(default=None, max_length=12)
    dietary_preferences: list[str] | None = Field(default=None, max_length=12)
    accessibility_needs: list[str] | None = Field(default=None, max_length=12)
    travel_interests: list[str] | None = Field(default=None, max_length=16)
    inferred_interests: list[str] | None = Field(default=None, max_length=16)
    saved_filters: SavedFiltersPayload | None = None
    filter_prompt_enabled: bool | None = None
    additional_preferences: dict[str, Any] | None = None


class PreferencesResponse(BaseModel):
    travel_styles: list[str]
    dietary_preferences: list[str]
    accessibility_needs: list[str]
    travel_interests: list[str]
    inferred_interests: list[str]
    saved_filters: dict[str, Any]
    filter_prompt_enabled: bool
    additional_preferences: dict[str, Any]


def _ensure_preferences(db: Session, user: User) -> TravelPreference:
    pref = db.query(TravelPreference).filter_by(user_id=user.id).one_or_none()
    if pref is None:
        pref = TravelPreference(
            user_id=user.id,
            travel_styles=[],
            dietary_preferences=[],
            accessibility_needs=[],
            travel_interests=[],
            inferred_interests=[],
            saved_filters={},
            filter_prompt_enabled=True,
            additional_preferences={},
        )
        db.add(pref)
        db.commit()
        db.refresh(pref)
    return pref


def _serialize(pref: TravelPreference) -> PreferencesResponse:
    return PreferencesResponse(
        travel_styles=list(pref.travel_styles or []),
        dietary_preferences=list(pref.dietary_preferences or []),
        accessibility_needs=list(pref.accessibility_needs or []),
        travel_interests=list(pref.travel_interests or []),
        inferred_interests=list(pref.inferred_interests or []),
        saved_filters=dict(pref.saved_filters or {}),
        filter_prompt_enabled=bool(pref.filter_prompt_enabled),
        additional_preferences=dict(pref.additional_preferences or {}),
    )


def build_preferences_router(api_prefix: str) -> APIRouter:
    router = APIRouter(prefix=f"{api_prefix}/users/me/preferences", tags=["preferences"])

    @router.get("", response_model=PreferencesResponse)
    def get_preferences(
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> PreferencesResponse:
        return _serialize(_ensure_preferences(db, user))

    @router.patch(
        "",
        response_model=PreferencesResponse,
        dependencies=[Depends(require_csrf)],
    )
    def update_preferences(
        body: PreferencesUpdateRequest,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> PreferencesResponse:
        pref = _ensure_preferences(db, user)
        changes = body.model_dump(exclude_unset=True)
        valid_interests = set(ALL_INTERESTS)
        for field in ("travel_interests", "inferred_interests"):
            if field in changes and changes[field] is not None:
                changes[field] = list(
                    dict.fromkeys(
                        item.strip().lower()
                        for item in changes[field]
                        if item.strip().lower() in valid_interests
                    )
                )
        if "saved_filters" in changes and changes["saved_filters"] is not None:
            if isinstance(body.saved_filters, SavedFiltersPayload):
                changes["saved_filters"] = body.saved_filters.model_dump(exclude_none=True)
        for field, value in changes.items():
            if value is not None:
                setattr(pref, field, value)
        db.commit()
        db.refresh(pref)
        return _serialize(pref)

    @router.post(
        "/record-filter-usage",
        response_model=PreferencesResponse,
        dependencies=[Depends(require_csrf)],
    )
    def record_filter_usage(
        body: SavedFiltersPayload,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> PreferencesResponse:
        """Records repeated filter patterns; saves suggested filter defaults only after >=2 uses."""
        pref = _ensure_preferences(db, user)
        extra = dict(pref.additional_preferences or {})
        history: list[dict[str, Any]] = list(extra.get("recent_filter_uses", []))
        current = body.model_dump(exclude_none=True)
        if current:
            history = [*history[-4:], current]
            extra["recent_filter_uses"] = history
            pref.additional_preferences = extra
            # Only promote filters when repeated across >=2 searches (never from a single search).
            if len(history) >= 2 and history[-1] == history[-2]:
                pref.saved_filters = current
            db.commit()
            db.refresh(pref)
        return _serialize(pref)

    return router
