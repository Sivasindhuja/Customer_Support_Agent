from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import (
    generate_csrf_token,
    generate_session_id,
    hash_password,
    session_expiry,
    utcnow,
    verify_password,
)
from app.models.entities import AuditEvent, Session as DbSession, User


def authenticate_user(db: Session, email: str, password: str) -> Optional[User]:
    user = db.execute(select(User).where(User.email == email.lower())).scalar_one_or_none()
    if not user or not user.is_active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def create_user_session(db: Session, user: User) -> DbSession:
    settings = get_settings()
    sess = DbSession(
        id=generate_session_id(),
        user_id=user.id,
        csrf_token=generate_csrf_token(),
        expires_at=session_expiry(settings.session_max_age_seconds),
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return sess


def get_session_by_id(db: Session, session_id: str) -> Optional[DbSession]:
    sess = db.get(DbSession, session_id)
    if not sess:
        return None
    if sess.revoked_at is not None:
        return None
    expires = sess.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= utcnow():
        return None
    return sess


def revoke_session(db: Session, session_id: str) -> None:
    sess = db.get(DbSession, session_id)
    if sess and sess.revoked_at is None:
        sess.revoked_at = utcnow()
        db.add(sess)
        db.commit()


def record_audit(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: Optional[str],
    outcome: str,
    actor_user_id: Optional[str] = None,
    actor_role: Optional[str] = None,
    request_id: Optional[str] = None,
    conversation_id: Optional[str] = None,
    details_json: Optional[str] = None,
) -> None:
    evt = AuditEvent(
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        request_id=request_id,
        conversation_id=conversation_id,
        details_json=details_json,
    )
    db.add(evt)
    db.commit()


def ensure_password_hash(password: str) -> str:
    return hash_password(password)
