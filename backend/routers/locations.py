from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from backend.auth import AuthService, consume_rate_limit, utc_now
from backend.country_currency import (
    currency_for_country,
    locale_for_country,
    resolve_user_currency,
    timezone_for_country,
)
from backend.dependencies import (
    database_session,
    get_auth_service,
    get_current_user,
    require_csrf,
)
from backend.geocoding import (
    Geocoder,
    GeocodingConfigurationError,
    GeocodingProviderError,
)
from backend.location_schemas import (
    LocationCreateRequest,
    LocationResponse,
    LocationSearchRequest,
    LocationSearchResponse,
    LocationSuggestion,
    LocationUpdateRequest,
    ProfileResponse,
    ProfileUpdateRequest,
)
from backend.models import GeocodingCache, TravelPreference, User, UserLocation, UserProfile

SEARCH_WINDOW = timedelta(minutes=1)
SEARCH_USER_LIMIT = 20
GEOCODING_GLOBAL_WINDOW = timedelta(seconds=1)


def build_location_router(api_prefix: str) -> APIRouter:
    router = APIRouter(tags=["profile and locations"])
    profile_path = f"{api_prefix}/users/me/profile"
    locations_path = f"{api_prefix}/users/me/locations"

    @router.get(profile_path, response_model=ProfileResponse)
    def get_profile(
        request: Request,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> ProfileResponse:
        profile = ensure_profile(db, user)
        return make_profile_response(user, profile, db, request=request)

    @router.patch(
        profile_path,
        response_model=ProfileResponse,
        dependencies=[Depends(require_csrf)],
    )
    def update_profile(
        body: ProfileUpdateRequest,
        request: Request,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> ProfileResponse:
        profile = ensure_profile(db, user)
        changes = body.model_dump(exclude_unset=True)
        for field, value in changes.items():
            if value is not None or field == "preferred_departure_airport":
                setattr(user if field == "full_name" else profile, field, value)

        currency_explicitly_set = (
            "preferred_currency" in changes and changes["preferred_currency"] is not None
        )
        if currency_explicitly_set:
            profile.preferred_currency = changes["preferred_currency"].upper()
            _set_currency_overridden(db, user, True)
        elif "country_code" in changes and changes["country_code"] is not None:
            if not _is_currency_overridden(db, user):
                mapped = currency_for_country(profile.country_code)
                if mapped is not None:
                    profile.preferred_currency = mapped
            if "locale" not in changes and profile.locale in ("en", "en-US", ""):
                mapped_locale = locale_for_country(profile.country_code)
                if mapped_locale:
                    profile.locale = mapped_locale
            if "timezone_name" not in changes and profile.timezone_name in ("UTC", ""):
                mapped_tz = timezone_for_country(profile.country_code)
                if mapped_tz:
                    profile.timezone_name = mapped_tz

        db.commit()
        db.refresh(user)
        db.refresh(profile)
        return make_profile_response(user, profile, db, request=request)

    @router.get(locations_path, response_model=list[LocationResponse])
    def get_locations(
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> list[LocationResponse]:
        locations = (
            db.query(UserLocation)
            .filter_by(user_id=user.id)
            .order_by(UserLocation.created_at, UserLocation.id)
            .all()
        )
        return [LocationResponse.model_validate(location) for location in locations]

    @router.post(
        locations_path,
        response_model=LocationResponse,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(require_csrf)],
    )
    def create_location(
        body: LocationCreateRequest,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> LocationResponse:
        values = body.model_dump(exclude={"coordinates_storage_consent"})
        if body.latitude is not None:
            values["coordinates_consented_at"] = utc_now()
        location = UserLocation(user_id=user.id, **values)
        db.add(location)
        db.commit()
        db.refresh(location)
        return LocationResponse.model_validate(location)

    @router.patch(
        f"{locations_path}/{{location_id}}",
        response_model=LocationResponse,
        dependencies=[Depends(require_csrf)],
    )
    def update_location(
        location_id: UUID,
        body: LocationUpdateRequest,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> LocationResponse:
        location = owned_location(db, user.id, location_id)
        changes = body.model_dump(
            exclude_unset=True,
            exclude={"coordinates_storage_consent"},
        )
        if not changes:
            raise HTTPException(status_code=422, detail="At least one location field is required.")
        if "country_code" in changes and changes["country_code"] is not None:
            changes["country_code"] = changes["country_code"].upper()

        latitude = changes.get("latitude", location.latitude)
        longitude = changes.get("longitude", location.longitude)
        if (latitude is None) != (longitude is None):
            raise HTTPException(
                status_code=422,
                detail="Latitude and longitude must be provided together.",
            )
        if "latitude" in changes or "longitude" in changes:
            location.coordinates_consented_at = utc_now() if latitude is not None else None
        for field, value in changes.items():
            setattr(location, field, value)
        db.commit()
        db.refresh(location)
        return LocationResponse.model_validate(location)

    @router.delete(
        f"{locations_path}/{{location_id}}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(require_csrf)],
    )
    def delete_location(
        location_id: UUID,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> Response:
        location = owned_location(db, user.id, location_id)
        profile = ensure_profile(db, user)
        if profile.default_location_id == location.id:
            profile.default_location_id = None
        db.delete(location)
        db.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.put(
        f"{locations_path}/{{location_id}}/default",
        response_model=LocationResponse,
        dependencies=[Depends(require_csrf)],
    )
    def set_default_location(
        location_id: UUID,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> LocationResponse:
        location = owned_location(db, user.id, location_id)
        profile = ensure_profile(db, user)
        profile.default_location_id = location.id
        if location.country_code:
            profile.country_code = location.country_code.upper()
            if not _is_currency_overridden(db, user):
                mapped = currency_for_country(profile.country_code)
                if mapped is not None:
                    profile.preferred_currency = mapped
            if profile.locale in ("en", "en-US", ""):
                mapped_locale = locale_for_country(profile.country_code)
                if mapped_locale:
                    profile.locale = mapped_locale
            if profile.timezone_name in ("UTC", ""):
                mapped_tz = timezone_for_country(profile.country_code)
                if mapped_tz:
                    profile.timezone_name = mapped_tz
        db.commit()
        db.refresh(profile)
        return LocationResponse.model_validate(location)

    @router.post(
        f"{api_prefix}/locations/search",
        response_model=LocationSearchResponse,
        dependencies=[Depends(require_csrf)],
    )
    def search_locations(
        body: LocationSearchRequest,
        request: Request,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
        auth: AuthService = Depends(get_auth_service),
    ) -> LocationSearchResponse:
        cache_key = auth.digest(
            f"geoapify:v1:{body.query.casefold()}:{body.limit}",
            "geocoding-cache",
        )
        now = utc_now()
        db.execute(delete(GeocodingCache).where(GeocodingCache.expires_at <= now))
        db.commit()
        cached = db.get(GeocodingCache, cache_key)
        if cached is not None:
            results = [LocationSuggestion.model_validate(item) for item in cached.suggestions]
            return LocationSearchResponse(results=results)

        if not consume_rate_limit(
            db,
            auth,
            "geoapify:global",
            maximum=1,
            window=GEOCODING_GLOBAL_WINDOW,
        ):
            raise HTTPException(
                status_code=429,
                detail="Location search is temporarily rate-limited. Try again shortly.",
            )
        if not consume_rate_limit(
            db,
            auth,
            f"geoapify:user:{user.id}",
            maximum=SEARCH_USER_LIMIT,
            window=SEARCH_WINDOW,
        ):
            raise HTTPException(
                status_code=429,
                detail="Location search limit reached. Try again later.",
            )

        geocoder: Geocoder = request.app.state.geocoder
        try:
            results = geocoder.search(body.query, body.limit)
        except GeocodingConfigurationError:
            raise HTTPException(
                status_code=503,
                detail="Location search is not configured.",
            ) from None
        except GeocodingProviderError:
            raise HTTPException(
                status_code=502,
                detail="Location provider is temporarily unavailable.",
            ) from None

        cached_results = [result.model_dump(mode="json") for result in results]
        db.add(
            GeocodingCache(
                cache_key=cache_key,
                suggestions=cached_results,
                expires_at=now + timedelta(hours=24),
            )
        )
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            cached = db.get(GeocodingCache, cache_key)
            if cached is None:
                raise
            results = [LocationSuggestion.model_validate(item) for item in cached.suggestions]
        return LocationSearchResponse(results=results)

    return router


def ensure_profile(db: Session, user: User) -> UserProfile:
    if user.profile is None:
        user.profile = UserProfile()
        db.add(user.profile)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            profile = db.query(UserProfile).filter_by(user_id=user.id).one_or_none()
            if profile is None:
                raise
            return profile
        db.refresh(user)
    return user.profile


def _is_currency_overridden(db: Session, user: User) -> bool:
    pref = db.query(TravelPreference).filter_by(user_id=user.id).one_or_none()
    if pref is None or not isinstance(pref.additional_preferences, dict):
        return False
    return bool(pref.additional_preferences.get("currency_overridden"))


def _set_currency_overridden(db: Session, user: User, overridden: bool) -> None:
    pref = db.query(TravelPreference).filter_by(user_id=user.id).one_or_none()
    if pref is None:
        pref = TravelPreference(
            user_id=user.id,
            additional_preferences={"currency_overridden": overridden},
        )
        db.add(pref)
    else:
        extra = dict(pref.additional_preferences or {})
        extra["currency_overridden"] = overridden
        pref.additional_preferences = extra
        flag_modified(pref, "additional_preferences")


def make_profile_response(
    user: User,
    profile: UserProfile,
    db: Session | None = None,
    *,
    request: Request | None = None,
) -> ProfileResponse:
    default_location = profile.default_location
    overridden = _is_currency_overridden(db, user) if db is not None else False
    effective_country = profile.country_code or (
        default_location.country_code if default_location is not None else None
    )
    locale_hint = profile.locale or (
        request.headers.get("accept-language") if request is not None else None
    )
    resolution = resolve_user_currency(
        saved_profile_currency=profile.preferred_currency,
        currency_overridden=overridden,
        country_code=effective_country,
        locale_tag=locale_hint,
        fallback_default=None,
    )
    return ProfileResponse(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        preferred_currency=resolution.currency or profile.preferred_currency,
        resolved_currency=resolution.currency,
        currency_source=resolution.source,
        currency_selection_required=resolution.selection_required,
        currency_overridden=overridden,
        preferred_departure_airport=profile.preferred_departure_airport,
        country_code=effective_country,
        theme_preference=profile.theme_preference,
        locale=profile.locale,
        timezone_name=profile.timezone_name,
        default_location=(
            None if default_location is None else LocationResponse.model_validate(default_location)
        ),
    )


def owned_location(db: Session, user_id: UUID, location_id: UUID) -> UserLocation:
    location = db.query(UserLocation).filter_by(id=location_id, user_id=user_id).first()
    if location is None:
        raise HTTPException(status_code=404, detail="Location not found.")
    return location
