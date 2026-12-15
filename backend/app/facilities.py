import asyncio
from datetime import date
from starlette.concurrency import run_in_threadpool
from .facility_events import subscribe
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .accounts import Email, FacilityCookie, Name, Phone, SessionCookie, password_hasher
from .ai.facility_routes import nearest_node
from .database import SessionLocal, duplicate_email
from .fleet import Latitude, Longitude, UnitType
from .models import EmergencyReport, Facility, FacilityAlert, ReportResponse, User, UserProfile
from .reports import private_response, require_user

router = APIRouter(tags=["facilities"], dependencies=[Depends(private_response)])
Offset = Annotated[int, Field(ge=0)]


class RegistrationDetails(BaseModel):
    contact_name: Name
    address: Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=240)]
    staff_count: Annotated[int, Field(ge=0, le=10000)]
    staff_roles: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    equipment: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class Application(BaseModel):
    registration_details: RegistrationDetails
    name: Name
    email: Email
    phone: Phone
    password: Annotated[str, StringConstraints(min_length=12, max_length=128)]
    kind: UnitType
    latitude: Latitude
    longitude: Longitude


class Review(BaseModel):
    status: Literal["approved", "declined"]


@router.post("/facilities/register", status_code=201)
def register(data: Application):
    if nearest_node(data.latitude, data.longitude) is None:
        raise HTTPException(422, "Place the entrance within 350 metres of a mapped road.")
    try:
        with SessionLocal.begin() as session:
            user = User(name=data.name, email=data.email, role="facility", password_hash=password_hasher.hash(data.password))
            session.add(user)
            session.flush()
            session.add(Facility(user_id=user.id, **data.model_dump(exclude={"name", "email", "password"})))
    except IntegrityError as exc:
        if duplicate_email(exc):
            raise HTTPException(409, "An account already uses this email.") from exc
        raise
    return {"status": "pending"}


def facility_view(facility, user):
    return {"id": user.id, "name": user.name, "email": user.email, "kind": facility.kind,
            "phone": facility.phone, "latitude": facility.latitude, "longitude": facility.longitude,
            "status": facility.status, "registration_details": facility.registration_details}


@router.get("/office/facilities")
def applications(token: SessionCookie = None, offset: Offset = 0):
    with SessionLocal() as session:
        require_user(session, token, "admin")
        rows = session.execute(select(Facility, User).join(User).order_by(
            (Facility.status == "pending").desc(), Facility.user_id.desc(),
        ).offset(offset).limit(21)).all()
        return {"items": [facility_view(f, u) for f, u in rows[:20]], "more": len(rows) > 20}


@router.patch("/office/facilities/{facility_id}")
def review(facility_id: int, data: Review, token: SessionCookie = None):
    with SessionLocal.begin() as session:
        require_user(session, token, "admin")
        changed = session.execute(update(Facility).where(
            Facility.user_id == facility_id, Facility.status == "pending",
        ).values(status=data.status))
        if changed.rowcount != 1:
            raise HTTPException(409, "This registration is no longer awaiting review.")
    return {"status": data.status}


@router.get("/facilities/latest-alert")
def latest_alert(token: FacilityCookie = None):
    """Small polling response for a signed-in facility's Android notification service."""
    with SessionLocal() as session:
        user = require_user(session, token, "facility")
        if session.get(Facility, user.id).status != "approved":
            raise HTTPException(403, "Facility approval is required.")
        latest = session.scalar(select(FacilityAlert.report_id).where(
            FacilityAlert.facility_id == user.id,
        ).order_by(FacilityAlert.report_id.desc()).limit(1))
        return {"facility_id": user.id, "latest_id": latest or 0}


def notification_batch(token, after, account):
    with SessionLocal() as session:
        user = require_user(session, token, "facility")
        facility = session.get(Facility, user.id)
        if facility.status != "approved":
            raise HTTPException(403, "Facility approval is required.")
        cursor = after if user.id == account else 0
        rows = session.execute(
            select(EmergencyReport, User, UserProfile)
            .select_from(FacilityAlert)
            .join(EmergencyReport, EmergencyReport.id == FacilityAlert.report_id)
            .join(User, User.id == EmergencyReport.owner_id)
            .outerjoin(UserProfile, UserProfile.user_id == User.id)
            .where(FacilityAlert.facility_id == user.id, FacilityAlert.report_id > cursor,
                   FacilityAlert.acknowledged.is_(False), EmergencyReport.status != "resolved")
            .order_by(FacilityAlert.report_id).limit(50)
        ).all()
        today = date.today()
        details = []
        for report, reporter, profile in rows:
            birth = profile.date_of_birth if profile else None
            age = today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day)) if birth else None
            details.append({"id": report.id, "category": report.category, "description": report.description,
                            "reporter_name": reporter.name, "reporter_age": age})
        return {"facility_id": user.id, "report_ids": [report.id for report, _, _ in rows], "reports": details}


@router.get("/facilities/notifications")
async def notifications(token: FacilityCookie = None, after: Offset = 0, account: Offset = 0,
                        wait: Annotated[int, Field(ge=0, le=20)] = 0):
    batch = await run_in_threadpool(notification_batch, token, after, account)
    if not wait or batch["report_ids"] or batch["facility_id"] != account:
        return batch
    with subscribe(account) as event:
        batch = await run_in_threadpool(notification_batch, token, after, account)
        if not batch["report_ids"]:
            try:
                await asyncio.wait_for(event.wait(), wait)
            except TimeoutError:
                pass
            batch = await run_in_threadpool(notification_batch, token, after, account)
        return batch


@router.get("/facilities/inbox")
def inbox(token: FacilityCookie = None, offset: Offset = 0):
    with SessionLocal() as session:
        user = require_user(session, token, "facility")
        facility = session.get(Facility, user.id)
        result = {"facility": facility_view(facility, user), "alerts": [], "more": False}
        if facility.status != "approved":
            return result
        rows = session.execute(select(FacilityAlert, EmergencyReport, User, UserProfile).select_from(FacilityAlert)
            .join(EmergencyReport, EmergencyReport.id == FacilityAlert.report_id)
            .join(User, User.id == EmergencyReport.owner_id)
            .outerjoin(UserProfile, UserProfile.user_id == User.id).where(
            FacilityAlert.facility_id == user.id,
        ).order_by(FacilityAlert.report_id.desc()).offset(offset).limit(21)).all()
        today = date.today()
        for alert, report, reporter, profile in rows[:20]:
            birth = profile.date_of_birth if profile else None
            age = today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day)) if birth else None
            result["alerts"].append({
                "id": report.id, "category": report.category, "priority": report.priority, "status": report.status,
                "severity": report.severity, "reporter": {
                    "name": reporter.name, "age": age, "phone": profile.phone if profile else None,
                    "emergency_contact_name": profile.emergency_contact_name if profile else None,
                    "emergency_contact_phone": profile.emergency_contact_phone if profile else None,
                    "emergency_contact_relation": profile.emergency_contact_relation if profile else None,
                    "blood_group": profile.blood_group if profile else None,
                    "medical_history": profile.medical_history if profile else None,
                    "disability": profile.disability if profile else None,
                },
                "description": report.description, "created_at": report.created_at, "affected_people": report.affected_people,
                "immediate_danger": report.immediate_danger, "latitude": report.latitude, "longitude": report.longitude,
                "distance_m": alert.distance_m, "route": alert.route, "acknowledged": alert.acknowledged,
            })
        result["more"] = len(rows) > 20
        return result


@router.post("/facilities/alerts/{report_id}/acknowledge")
def acknowledge(report_id: int, token: FacilityCookie = None):
    with SessionLocal.begin() as session:
        user = require_user(session, token, "facility")
        if session.get(Facility, user.id).status != "approved":
            raise HTTPException(403, "Facility approval is required.")
        alert = session.get(FacilityAlert, (user.id, report_id))
        if alert is None:
            raise HTTPException(404, "Alert not found.")
        changed = session.execute(update(FacilityAlert).where(
            FacilityAlert.facility_id == user.id, FacilityAlert.report_id == report_id,
            FacilityAlert.acknowledged.is_(False),
        ).values(acknowledged=True))
        if changed.rowcount:
            report = session.get(EmergencyReport, report_id)
            if report.status == "resolved":
                raise HTTPException(409, "This incident has already been resolved.")
            if report.status == "pending":
                report.status = "under_review"
            session.add(ReportResponse(report_id=report_id, admin_id=user.id, status=report.status,
                                       note=f"{user.name} acknowledged the facility alert."))
    return {"acknowledged": True}
