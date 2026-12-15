"""Simulated fleet capabilities and staff fleet management."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import and_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .accounts import SessionCookie
from .capabilities import REQUIREMENTS
from .database import SessionLocal
from .map_area import EAST, NORTH, SOUTH, WEST
from .models import Dispatch, EmergencyUnit
from .reports import Category, private_response, require_user

router = APIRouter(prefix="/units", tags=["fleet"], dependencies=[Depends(private_response)])
UnitType = Literal["ambulance", "fire_truck", "rescue", "police"]
ManualStatus = Literal["available", "unavailable"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Latitude = Annotated[float, Field(ge=SOUTH, le=NORTH)]
Longitude = Annotated[float, Field(ge=WEST, le=EAST)]
Speed = Annotated[float, Field(gt=0, allow_inf_nan=False)]

ACTIVE_DISPATCH = Dispatch.status.in_(("assigned", "en_route", "arrived"))

class UnitCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    unit_type: UnitType
    latitude: Latitude
    longitude: Longitude
    speed_kmh: Speed = 40
    active: bool = True
    status: ManualStatus = "available"


class UnitPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    unit_type: UnitType | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    speed_kmh: Speed | None = None
    active: bool | None = None
    status: ManualStatus | None = None


class UnitView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    unit_type: str
    latitude: float
    longitude: float
    speed_kmh: float
    active: bool
    status: str


@router.get("")
def list_units(token: SessionCookie = None) -> list[UnitView]:
    with SessionLocal() as session:
        require_user(session, token, "operator", "admin")
        rows = session.execute(select(EmergencyUnit, Dispatch.status).outerjoin(
            Dispatch, and_(Dispatch.unit_id == EmergencyUnit.id, ACTIVE_DISPATCH)
        ).order_by(EmergencyUnit.id))
        fleet = []
        for unit, dispatch_status in rows:
            view = UnitView.model_validate(unit)
            if dispatch_status is not None:
                view.status = "assigned"
            fleet.append(view)
        return fleet


@router.get("/requirements")
def unit_requirements(token: SessionCookie = None) -> dict[Category, tuple[UnitType, ...]]:
    with SessionLocal() as session:
        require_user(session, token, "operator", "admin")
    return REQUIREMENTS


def save_unit(session: Session, unit: EmergencyUnit, explicit_status: bool) -> UnitView:
    if not unit.active and unit.status == "available":
        if explicit_status:
            raise HTTPException(409, "An inactive unit cannot be available.")
        unit.status = "unavailable"
    try:
        session.flush()
    except IntegrityError:
        raise HTTPException(409, "A unit already uses that name.") from None
    return UnitView.model_validate(unit)


@router.post("", status_code=201)
def create_unit(data: UnitCreate, token: SessionCookie = None) -> UnitView:
    with SessionLocal.begin() as session:
        require_user(session, token, "admin")
        unit = EmergencyUnit(**data.model_dump())
        session.add(unit)
        return save_unit(session, unit, "status" in data.model_fields_set)


@router.patch("/{unit_id}")
def patch_unit(unit_id: int, data: UnitPatch, token: SessionCookie = None) -> UnitView:
    with SessionLocal.begin() as session:
        # Serialize dispatch reservations and fleet edits before inspecting either state.
        sqlite = session.get_bind().dialect.name == "sqlite"
        if sqlite:
            session.execute(text("BEGIN IMMEDIATE"))
        require_user(session, token, "admin")
        unit = session.get(EmergencyUnit, unit_id, with_for_update=not sqlite)
        if unit is None:
            raise HTTPException(404, "Unit not found.")
        changes = data.model_dump(exclude_unset=True)
        if not changes or None in changes.values():
            raise HTTPException(422, "Supply at least one field and a value for every changed field.")
        assigned = session.scalar(select(Dispatch.id).where(
            Dispatch.unit_id == unit_id, ACTIVE_DISPATCH
        ).limit(1))
        if assigned is not None or unit.status not in ("available", "unavailable"):
            raise HTTPException(409, "This unit is busy. Complete its assignment before editing it.")
        for field, value in changes.items():
            setattr(unit, field, value)
        return save_unit(session, unit, "status" in changes)
