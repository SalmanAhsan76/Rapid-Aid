import os
import secrets
import time
from base64 import b64decode
from datetime import date
from hashlib import sha256
from subprocess import DEVNULL, PIPE, CalledProcessError, TimeoutExpired, run
from typing import Annotated, Literal

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, PastDate, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .database import SessionLocal
from .models import AccountSession, ProfilePhoto, User, UserProfile

router = APIRouter(prefix="/auth", tags=["accounts"])
password_hasher = PasswordHasher()
dummy_hash = password_hasher.hash(secrets.token_urlsafe(32))
cookie_name = "rapid_aid_session"
session_seconds = 8 * 60 * 60
persistent_session_seconds = 10 * 365 * 24 * 60 * 60
secure_cookies = os.getenv("RAPID_AID_SECURE_COOKIES") == "1"
max_photo_bytes = 6 * 1024 * 1024

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Email = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=7, max_length=35, pattern=r"^\+?[0-9(). \-]*[0-9][0-9(). \-]*$")]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1500)]
Role = Literal["public", "operator", "admin", "facility"]
staff_cookie = "rapid_aid_staff_session"
facility_cookie = "rapid_aid_facility_session"
FacilityCookie = Annotated[str | None, Cookie(alias=facility_cookie)]
def select_session(request: Request, public: Annotated[str | None, Cookie(alias=cookie_name)] = None,
                   staff: Annotated[str | None, Cookie(alias=staff_cookie)] = None) -> str | None:
    if request.headers.get("X-Rapid-Portal") == "staff" or request.url.path.startswith("/office/"):
        return staff
    return public


SessionCookie = Annotated[str | None, Depends(select_session)]


class Credentials(BaseModel):
    email: Email
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    portal: Role = "public"


class Registration(BaseModel):
    name: Name
    email: Email
    password: Annotated[str, StringConstraints(min_length=12, max_length=128)]
    date_of_birth: PastDate
    birthplace: Name
    phone: Phone
    emergency_contact_name: Name
    emergency_contact_phone: Phone
    emergency_contact_relation: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    blood_group: Literal["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"] | None = None
    medical_history: Notes | None = None
    disability: Notes | None = None
    photo_base64: Annotated[str, StringConstraints(min_length=1, max_length=4 * (max_photo_bytes // 3))]


class Account(BaseModel):
    name: str
    email: str
    role: Role


class PublicProfile(BaseModel):
    date_of_birth: date | None
    birthplace: str
    phone: str
    emergency_contact_name: str
    emergency_contact_phone: str
    emergency_contact_relation: str
    blood_group: str | None
    medical_history: str | None
    disability: str | None


def token_digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def normalize_profile_photo(encoded: str) -> bytes:
    try:
        raw = b64decode(encoded, validate=True)
        if len(raw) > max_photo_bytes:
            raise ValueError("Photo exceeds the upload size limit.")
        if raw.startswith(b"\xff\xd8\xff"):
            decoder = "mjpeg"
        elif raw.startswith(b"\x89PNG\r\n\x1a\n"):
            decoder = "png"
        elif raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
            decoder = "webp"
        else:
            raise ValueError("Unsupported photo format.")

        result = run(
            [
                "ffmpeg", "-loglevel", "error", "-xerror", "-nostdin",
                "-threads", "1", "-max_pixels", "24000000",
                "-f", "image2pipe", "-c:v", decoder, "-i", "pipe:0",
                "-filter_threads", "1",
                "-vf", "scale=w='min(1200,iw)':h='min(1200,ih)':force_original_aspect_ratio=decrease",
                "-frames:v", "1", "-map_metadata", "-1", "-threads", "1",
                "-f", "image2pipe", "-c:v", "mjpeg", "pipe:1",
            ],
            input=raw, stdout=PIPE, stderr=DEVNULL, check=True, timeout=8,
        )
        if not result.stdout:
            raise ValueError("Photo decoder produced no image.")
        return result.stdout
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail="Photo processing is unavailable.") from exc
    except (ValueError, CalledProcessError, TimeoutExpired) as exc:
        raise HTTPException(status_code=422, detail="Choose a valid JPG, PNG, or WebP photo up to 6 MB.") from exc


@router.post("/register", status_code=201)
def register(data: Registration) -> None:
    photo = normalize_profile_photo(data.photo_base64)
    try:
        with SessionLocal.begin() as session:
            user = User(name=data.name, email=data.email, password_hash=password_hasher.hash(data.password))
            session.add(user)
            session.flush()
            profile = data.model_dump(exclude={"name", "email", "password", "photo_base64"})
            session.add(UserProfile(user_id=user.id, **profile))
            session.add(ProfilePhoto(user_id=user.id, jpeg=photo))
    except IntegrityError as exc:
        if str(exc.orig) == "UNIQUE constraint failed: users.email":
            raise HTTPException(status_code=409, detail="An account already uses this email.") from exc
        raise


@router.post("/login")
def login(data: Credentials, response: Response,
          public_token: Annotated[str | None, Cookie(alias=cookie_name)] = None,
          staff_token: Annotated[str | None, Cookie(alias=staff_cookie)] = None,
          facility_token: FacilityCookie = None) -> Account:
    facility_login = data.portal == "facility"
    token = facility_token if facility_login else staff_token if data.portal in ("admin", "operator") else public_token
    with SessionLocal.begin() as session:
        user = session.scalar(select(User).where(User.email == data.email))
        try:
            password_hasher.verify(user.password_hash if user else dummy_hash, data.password)
        except (VerificationError, InvalidHashError) as exc:
            raise HTTPException(status_code=401, detail="The email or password is incorrect.") from exc

        if user is None or not user.active or user.role != data.portal:
            raise HTTPException(status_code=401, detail="The email or password is incorrect.")

        now = int(time.time())
        session.execute(delete(AccountSession).where(AccountSession.expires_at <= now))
        if token:
            session.execute(delete(AccountSession).where(AccountSession.token_hash == token_digest(token)))

        new_token = secrets.token_urlsafe(32)
        lifetime = persistent_session_seconds if user.role in ("public", "facility") else session_seconds
        session.add(AccountSession(token_hash=token_digest(new_token), user_id=user.id, expires_at=now + lifetime))
        account = Account(name=user.name, email=user.email, role=data.portal)

    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        facility_cookie if facility_login else staff_cookie if data.portal in ("admin", "operator") else cookie_name,
        new_token, max_age=lifetime if data.portal in ("public", "facility") else None, httponly=True, samesite="strict",
        secure=secure_cookies,
    )
    return account


@router.get("/me")
def current_account(response: Response, token: SessionCookie = None, facility_token: FacilityCookie = None,
                    portal: Literal["facility"] | None = None) -> Account:
    response.headers["Cache-Control"] = "no-store"
    with SessionLocal.begin() as session:
        selected_token = facility_token if portal else token
        user = signed_in_user(session, selected_token)
        if user and (user.role == "facility") == bool(portal):
            if user.role in ("public", "facility"):
                record = session.get(AccountSession, token_digest(selected_token))
                record.expires_at = int(time.time()) + persistent_session_seconds
                response.set_cookie(facility_cookie if portal else cookie_name, selected_token,
                                    max_age=persistent_session_seconds, httponly=True,
                                    samesite="strict", secure=secure_cookies)
            return Account(name=user.name, email=user.email, role=user.role)
    raise HTTPException(status_code=401, detail="Please sign in.")


def signed_in_user(session: Session, token: str | None) -> User | None:
    if not token:
        return None
    return session.scalar(
        select(User).join(AccountSession).where(
            AccountSession.token_hash == token_digest(token),
            AccountSession.expires_at > int(time.time()),
            User.active.is_(True),
        )
    )


def profile_user_id(session: Session, token: str | None) -> int:
    user = signed_in_user(session, token)
    if user is None:
        raise HTTPException(status_code=401, detail="Please sign in.")
    if user.role != "public":
        raise HTTPException(status_code=403, detail="This profile is available to user accounts.")
    return user.id


@router.get("/profile")
def current_profile(response: Response, token: SessionCookie = None) -> PublicProfile | None:
    response.headers["Cache-Control"] = "no-store"
    with SessionLocal() as session:
        profile = session.get(UserProfile, profile_user_id(session, token))
        return PublicProfile.model_validate(profile, from_attributes=True) if profile else None


class BirthDateUpdate(BaseModel):
    date_of_birth: PastDate


@router.patch("/profile/date-of-birth", status_code=204)
def update_birth_date(data: BirthDateUpdate, token: SessionCookie = None) -> None:
    with SessionLocal.begin() as session:
        profile = session.get(UserProfile, profile_user_id(session, token))
        if profile is None:
            raise HTTPException(status_code=404, detail="Profile not found.")
        profile.date_of_birth = data.date_of_birth


@router.get("/profile/photo")
def current_profile_photo(token: SessionCookie = None) -> Response:
    with SessionLocal() as session:
        photo = session.get(ProfilePhoto, profile_user_id(session, token))
        if photo is None:
            raise HTTPException(status_code=404, detail="No profile photo.")
        return Response(photo.jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/logout", status_code=204)
def logout(response: Response, request: Request, token: SessionCookie = None, facility_token: FacilityCookie = None,
           portal: Literal["facility"] | None = None) -> None:
    if portal:
        token = facility_token
    if token:
        with SessionLocal.begin() as session:
            session.execute(delete(AccountSession).where(AccountSession.token_hash == token_digest(token)))
    response.delete_cookie(facility_cookie if portal else staff_cookie if request.headers.get("X-Rapid-Portal") == "staff"
                           else cookie_name, httponly=True, samesite="strict", secure=secure_cookies)
