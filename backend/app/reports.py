from datetime import datetime
from uuid import uuid4
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import case, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .accounts import Email, Name, PublicProfile, SessionCookie, password_hasher, signed_in_user
from .ai.priority_engine import PriorityDecision, Severity, assess_priority
from .database import SessionLocal, duplicate_email
from .facility_events import assigned
from .facility_assignments import assign_facilities
from .map_area import DEMO_AREA, EAST, NORTH, SOUTH, WEST
from .models import AccountSession, EmergencyReport, ProfilePhoto, ReportResponse, User, UserProfile

ReportStatus = Literal["pending", "under_review", "dispatched", "resolved"]
Category = Literal["medical", "fire", "collapse", "security", "accident", "flood", "wild_animal"]
ReportText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


def private_response(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


public_router = APIRouter(tags=["emergency reports"], dependencies=[Depends(private_response)])
office_router = APIRouter(prefix="/office", tags=["office"], dependencies=[Depends(private_response)])


class PriorityInput(BaseModel):
    severity: Severity
    affected_people: Annotated[int, Field(ge=0, le=1_000_000)]
    immediate_danger: bool


class ReportInput(PriorityInput):
    category: Category
    description: ReportText
    latitude: Annotated[float, Field(ge=-90, le=90)]
    longitude: Annotated[float, Field(ge=-180, le=180)]


class ReportUpdate(BaseModel):
    status: ReportStatus
    note: ReportText


class HistorySummary(BaseModel):
    id: int
    category: Category
    severity: Severity
    priority: Severity | None
    status: ReportStatus
    created_at: datetime


class ReportSummary(HistorySummary):
    latitude: float
    longitude: float
    reporter: str


class HistoryDetail(HistorySummary):
    description: str
    affected_people: int
    immediate_danger: bool
    latitude: float
    longitude: float
    priority_reason: str | None
    priority_rule_id: str | None


class OfficeUser(BaseModel):
    id: int
    name: str
    email: str
    active: bool
    created_at: datetime


class OperatorPassword(BaseModel):
    password: Annotated[str, StringConstraints(min_length=12, max_length=128)]


class OperatorRegistration(OperatorPassword):
    name: Name
    email: Email


def require_user(session: Session, token: str | None, *roles: str) -> User:
    user = signed_in_user(session, token)
    if user is None:
        raise HTTPException(status_code=401, detail="Please sign in.")
    if user.role not in roles:
        raise HTTPException(status_code=403, detail="This action is restricted to the required account role.")
    return user


@public_router.get("/map/area")
def map_area() -> dict[str, float]:
    return DEMO_AREA


@public_router.post("/emergencies", status_code=201)
def submit_report(data: ReportInput, token: SessionCookie = None) -> dict:
    with SessionLocal.begin() as session:
        owner = require_user(session, token, "public")
        if not (SOUTH <= data.latitude <= NORTH and WEST <= data.longitude <= EAST):
            raise HTTPException(status_code=422, detail="Choose a location inside the Islamabad–Rawalpindi demo area.")
        decision = assess_priority(data.severity, data.affected_people, data.immediate_danger)
        report = EmergencyReport(
            owner_id=owner.id,
            priority=decision.priority,
            priority_rule_id=decision.rule_id,
            priority_reason=decision.reason,
            **data.model_dump(),
        )
        session.add(report)
        session.flush()
        recipients = assign_facilities(session, report)
        receipt = {"id": report.id, "status": report.status}
    assigned(recipients)
    return receipt


priority_order = case(
    {"critical": 0, "high": 1, "medium": 2, "low": 3},
    value=EmergencyReport.priority,
    else_=4,
)


def visible_reports(user: User):
    reports = select(EmergencyReport)
    if user.role == "public":
        return reports.where(EmergencyReport.owner_id == user.id)
    return reports


@public_router.get("/emergencies")
def report_history(
    offset: Annotated[int, Field(ge=0)] = 0,
    token: SessionCookie = None,
) -> dict:
    with SessionLocal() as session:
        user = require_user(session, token, "public", "operator")
        reports = visible_reports(user)
        if user.role == "operator":
            reports = reports.order_by(priority_order)
        rows = session.scalars(reports.order_by(EmergencyReport.id.desc()).offset(offset).limit(21)).all()
        return {
            "items": [HistorySummary.model_validate(row, from_attributes=True) for row in rows[:20]],
            "more": len(rows) > 20,
        }


@public_router.get("/emergencies/{report_id}")
def history_detail(report_id: int, token: SessionCookie = None) -> HistoryDetail:
    with SessionLocal() as session:
        user = require_user(session, token, "public", "operator")
        report = session.scalar(visible_reports(user).where(EmergencyReport.id == report_id))
        if report is None:
            raise HTTPException(status_code=404, detail="Report not found.")
        return HistoryDetail.model_validate(report, from_attributes=True)


@public_router.post("/ai/priority")
def preview_priority(data: PriorityInput, token: SessionCookie = None) -> PriorityDecision:
    with SessionLocal() as session:
        require_user(session, token, "operator", "admin")
    return assess_priority(data.severity, data.affected_people, data.immediate_danger)


@office_router.get("/overview")
def overview(token: SessionCookie = None) -> dict:
    with SessionLocal() as session:
        require_user(session, token, "admin")
        reports = dict(session.execute(
            select(EmergencyReport.status, func.count()).group_by(EmergencyReport.status)
        ).all())
        sqlite = session.get_bind().dialect.name == "sqlite"
        version = (session.scalar(select(func.sqlite_version())) if sqlite
                   else session.scalar(select(func.current_setting("server_version"))))
        return {
            "api": "FastAPI",
            "database": "SQLite" if sqlite else "PostgreSQL",
            "database_version": version,
            "sqlite_version": version if sqlite else None,
            "users": session.scalar(select(func.count()).select_from(User).where(User.role == "public", User.active.is_(True))),
            "reports": sum(reports.values()),
            "pending": reports.get("pending", 0),
            "resolved": reports.get("resolved", 0),
        }


@office_router.get("/users")
def list_users(
    offset: Annotated[int, Field(ge=0)] = 0,
    search: Annotated[str, Field(max_length=120)] = "",
    token: SessionCookie = None,
) -> dict:
    with SessionLocal() as session:
        require_user(session, token, "admin")
        users = select(User).where(User.role == "public", User.active.is_(True))
        if search.strip():
            query = search.strip()
            users = users.where(User.name.icontains(query, autoescape=True) | User.email.icontains(query, autoescape=True))
        rows = session.scalars(users.order_by(User.id.desc()).offset(offset).limit(21)).all()
        return {"items": [OfficeUser.model_validate(user, from_attributes=True) for user in rows[:20]], "more": len(rows) > 20}


@office_router.get("/operators")
def list_operators(offset: Annotated[int, Field(ge=0)] = 0, token: SessionCookie = None) -> dict:
    with SessionLocal() as session:
        require_user(session, token, "admin")
        rows = session.scalars(select(User).where(User.role == "operator", User.active.is_(True))
                               .order_by(User.id.desc()).offset(offset).limit(21)).all()
        return {"items": [OfficeUser.model_validate(user, from_attributes=True) for user in rows[:20]], "more": len(rows) > 20}


@office_router.post("/operators", status_code=201)
def create_operator(data: OperatorRegistration, token: SessionCookie = None) -> OfficeUser:
    try:
        with SessionLocal.begin() as session:
            require_user(session, token, "admin")
            user = User(name=data.name, email=data.email, role="operator",
                        password_hash=password_hasher.hash(data.password))
            session.add(user)
            session.flush()
            return OfficeUser.model_validate(user, from_attributes=True)
    except IntegrityError as exc:
        if duplicate_email(exc):
            raise HTTPException(409, "An account already uses this email.") from exc
        raise


@office_router.post("/operators/{user_id}/reset-password", status_code=204)
def reset_operator_password(user_id: int, data: OperatorPassword, token: SessionCookie = None) -> None:
    with SessionLocal.begin() as session:
        require_user(session, token, "admin")
        changed = session.execute(update(User).where(
            User.id == user_id, User.role == "operator", User.active.is_(True),
        ).values(password_hash=password_hasher.hash(data.password)))
        if changed.rowcount != 1:
            raise HTTPException(404, "Active operator not found.")
        session.execute(delete(AccountSession).where(AccountSession.user_id == user_id))


@office_router.post("/operators/{user_id}/remove", status_code=204)
def remove_operator(user_id: int, token: SessionCookie = None) -> None:
    with SessionLocal.begin() as session:
        require_user(session, token, "admin")
        changed = session.execute(update(User).where(
            User.id == user_id, User.role == "operator", User.active.is_(True),
        ).values(active=False, email=f"removed-{uuid4().hex}@invalid.invalid", password_hash="removed"))
        if changed.rowcount != 1:
            raise HTTPException(404, "Active operator not found.")
        session.execute(delete(AccountSession).where(AccountSession.user_id == user_id))


@office_router.get("/users/{user_id}")
def user_details(user_id: int, token: SessionCookie = None) -> dict:
    with SessionLocal() as session:
        require_user(session, token, "admin")
        user = session.get(User, user_id)
        if user is None or user.role != "public" or not user.active:
            raise HTTPException(status_code=404, detail="User not found.")
        profile = session.get(UserProfile, user_id)
        return {
            "user": OfficeUser.model_validate(user, from_attributes=True),
            "profile": PublicProfile.model_validate(profile, from_attributes=True) if profile else None,
        }


@office_router.post("/users/{user_id}/remove", status_code=204)
def remove_user(user_id: int, token: SessionCookie = None) -> None:
    with SessionLocal.begin() as session:
        require_user(session, token, "admin")
        removed = session.execute(update(User).where(
            User.id == user_id, User.role == "public", User.active.is_(True),
        ).values(active=False, email=f"removed-{uuid4().hex}@invalid.invalid",
                 password_hash="removed"))
        if removed.rowcount != 1:
            raise HTTPException(404, "Active user not found.")
        session.execute(delete(AccountSession).where(AccountSession.user_id == user_id))
        session.execute(delete(ProfilePhoto).where(ProfilePhoto.user_id == user_id))
        has_reports = session.scalar(select(EmergencyReport.id).where(
            EmergencyReport.owner_id == user_id).limit(1)) is not None
        if not has_reports:
            session.execute(delete(UserProfile).where(UserProfile.user_id == user_id))
            session.execute(update(User).where(User.id == user_id).values(name="Removed user"))


@office_router.get("/reports")
def list_reports(
    status: ReportStatus | None = None,
    offset: Annotated[int, Field(ge=0)] = 0,
    token: SessionCookie = None,
) -> dict:
    with SessionLocal() as session:
        require_user(session, token, "admin", "operator")
        reports = select(
            EmergencyReport.id, EmergencyReport.category, EmergencyReport.severity, EmergencyReport.status,
            EmergencyReport.priority, EmergencyReport.created_at, EmergencyReport.latitude, EmergencyReport.longitude,
            User.name.label("reporter"),
        ).join(User, EmergencyReport.owner_id == User.id)
        if status:
            reports = reports.where(EmergencyReport.status == status)
        rows = session.execute(
            reports.order_by(priority_order, EmergencyReport.id.desc()).offset(offset).limit(21)
        ).mappings().all()
        return {"items": [ReportSummary.model_validate(row) for row in rows[:20]], "more": len(rows) > 20}


@office_router.get("/reports/{report_id}")
def report_details(report_id: int, token: SessionCookie = None) -> dict:
    with SessionLocal() as session:
        require_user(session, token, "admin", "operator")
        report = session.get(EmergencyReport, report_id)
        if report is None:
            raise HTTPException(status_code=404, detail="Report not found.")
        owner = session.get(User, report.owner_id)
        profile = session.get(UserProfile, report.owner_id)
        history = session.execute(
            select(ReportResponse.id, ReportResponse.status, ReportResponse.note, ReportResponse.created_at, User.name.label("author"))
            .join(User, ReportResponse.admin_id == User.id)
            .where(ReportResponse.report_id == report_id)
            .order_by(ReportResponse.id.desc())
        ).mappings().all()
        return {
            "id": report.id,
            "category": report.category,
            "severity": report.severity,
            "description": report.description,
            "affected_people": report.affected_people,
            "immediate_danger": report.immediate_danger,
            "latitude": report.latitude,
            "longitude": report.longitude,
            "status": report.status,
            "priority": report.priority,
            "priority_reason": report.priority_reason,
            "priority_rule_id": report.priority_rule_id,
            "created_at": report.created_at,
            "reporter": OfficeUser.model_validate(owner, from_attributes=True),
            "reporter_phone": profile.phone if profile else None,
            "responses": [dict(row) for row in history],
        }


transitions = {
    "pending": {"pending", "under_review"},
    "under_review": {"under_review", "dispatched", "resolved"},
    "dispatched": {"dispatched", "resolved"},
    "resolved": {"resolved"},
}


@office_router.post("/reports/{report_id}/responses", status_code=201)
def respond(report_id: int, data: ReportUpdate, token: SessionCookie = None) -> dict:
    with SessionLocal.begin() as session:
        reviewer = require_user(session, token, "admin", "operator")
        report = session.get(EmergencyReport, report_id)
        if report is None:
            raise HTTPException(status_code=404, detail="Report not found.")
        if data.status not in transitions[report.status]:
            raise HTTPException(status_code=409, detail="That status is unavailable for this report.")
        if reviewer.role == "operator" and data.status != report.status and data.status != "under_review":
            raise HTTPException(status_code=403, detail="Operator accounts can move reports into review.")
        changed = session.execute(
            update(EmergencyReport)
            .where(EmergencyReport.id == report.id, EmergencyReport.status == report.status)
            .values(status=data.status)
        )
        if changed.rowcount != 1:
            raise HTTPException(status_code=409, detail="Another reviewer updated this report. Refresh and try again.")
        response = ReportResponse(report_id=report.id, admin_id=reviewer.id, status=data.status, note=data.note)
        session.add(response)
        session.flush()
        return {"id": response.id, "status": data.status}
