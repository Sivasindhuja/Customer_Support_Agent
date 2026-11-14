from typing import Optional

from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.models.entities import Session as DbSession, User
from app.services.auth_service import get_session_by_id


def get_current_session(
    request: Request,
    db: Session = Depends(get_db),
) -> DbSession:
    settings = get_settings()
    session_id = request.cookies.get(settings.session_cookie_name)
    if not session_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    sess = get_session_by_id(db, session_id)
    if not sess:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session")
    return sess


def get_current_user(
    sess: DbSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> User:
    user = db.get(User, sess.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive user")
    return user


def require_roles(*roles: str):
    def _dep(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
        return user
    return _dep


def enforce_csrf(
    request: Request,
    x_csrf_token: Optional[str] = Header(default=None, alias="X-CSRF-Token"),
    sess: DbSession = Depends(get_current_session),
) -> None:
    # Enforce CSRF on state-changing cookie-authenticated requests.
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    if not x_csrf_token or x_csrf_token != sess.csrf_token:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed")
