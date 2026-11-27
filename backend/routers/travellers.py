from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from backend.dependencies import database_session, get_current_user, require_csrf
from backend.models import TravellerProfile, User


class TravellerCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    full_name: str = Field(min_length=1, max_length=160)
    date_of_birth: date | None = None
    age: int | None = Field(default=None, ge=0, le=120)
    gender: Literal["female", "male", "non_binary", "prefer_not_to_say"] | None = None
    relationship_label: str | None = Field(default=None, max_length=48)

    @field_validator("date_of_birth")
    @classmethod
    def dob_not_in_future(cls, value: date | None) -> date | None:
        if value is not None and value > date.today():
            raise ValueError("Date of birth cannot be in the future.")
        return value


class TravellerUpdateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    full_name: str | None = Field(default=None, min_length=1, max_length=160)
    date_of_birth: date | None = None
    age: int | None = Field(default=None, ge=0, le=120)
    gender: Literal["female", "male", "non_binary", "prefer_not_to_say"] | None = None
    relationship_label: str | None = Field(default=None, max_length=48)

    @field_validator("date_of_birth")
    @classmethod
    def dob_not_in_future(cls, value: date | None) -> date | None:
        if value is not None and value > date.today():
            raise ValueError("Date of birth cannot be in the future.")
        return value


class TravellerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    full_name: str
    date_of_birth: date | None
    age: int | None
    gender: str | None
    relationship_label: str | None
    created_at: datetime
    updated_at: datetime


def build_traveller_router(api_prefix: str) -> APIRouter:
    router = APIRouter(prefix=f"{api_prefix}/users/me/travellers", tags=["travellers"])

    @router.get("", response_model=list[TravellerResponse])
    def list_travellers(
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> list[TravellerResponse]:
        rows = (
            db.query(TravellerProfile)
            .filter_by(user_id=user.id)
            .order_by(TravellerProfile.created_at.asc(), TravellerProfile.id.asc())
            .all()
        )
        return [TravellerResponse.model_validate(row) for row in rows]

    @router.post(
        "",
        response_model=TravellerResponse,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(require_csrf)],
    )
    def create_traveller(
        body: TravellerCreateRequest,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> TravellerResponse:
        computed_age = body.age
        if computed_age is None and body.date_of_birth is not None:
            today = date.today()
            computed_age = today.year - body.date_of_birth.year - (
                (today.month, today.day) < (body.date_of_birth.month, body.date_of_birth.day)
            )
        record = TravellerProfile(
            user_id=user.id,
            full_name=body.full_name,
            date_of_birth=body.date_of_birth,
            age=computed_age,
            gender=body.gender,
            relationship_label=body.relationship_label,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return TravellerResponse.model_validate(record)

    @router.patch(
        "/{traveller_id}",
        response_model=TravellerResponse,
        dependencies=[Depends(require_csrf)],
    )
    def update_traveller(
        traveller_id: UUID,
        body: TravellerUpdateRequest,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> TravellerResponse:
        record = db.query(TravellerProfile).filter_by(id=traveller_id, user_id=user.id).first()
        if record is None:
            raise HTTPException(status_code=404, detail="Traveller profile not found.")
        changes = body.model_dump(exclude_unset=True)
        if not changes:
            raise HTTPException(status_code=422, detail="At least one traveller field is required.")
        for field, value in changes.items():
            setattr(record, field, value)
        db.commit()
        db.refresh(record)
        return TravellerResponse.model_validate(record)

    @router.delete(
        "/{traveller_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(require_csrf)],
    )
    def delete_traveller(
        traveller_id: UUID,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> Response:
        record = db.query(TravellerProfile).filter_by(id=traveller_id, user_id=user.id).first()
        if record is None:
            raise HTTPException(status_code=404, detail="Traveller profile not found.")
        db.delete(record)
        db.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
