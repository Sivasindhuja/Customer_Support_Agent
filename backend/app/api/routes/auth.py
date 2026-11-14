import json
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import enforce_csrf, get_current_session, get_current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.models.entities import Session as DbSession, User
from app.schemas.auth import AuthResponse, LoginRequest, MessageResponse, UserOut
from app.services.auth_service import authenticate_user, create_user_session, record_audit, revoke_session

router = APIRouter(prefix="/auth", tags=["auth"])


def _user_out(user: User) -> UserOut:
    customer_id = user.customer.id if getattr(user, "customer", None) else None
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        customer_id=customer_id,
    )


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    settings = get_settings()
    user = authenticate_user(db, payload.email, payload.password)
    if not user:
        record_audit(
            db,
            action="auth.login",
            resource_type="user",
            resource_id=None,
            outcome="failure",
            request_id=getattr(request.state, "request_id", None),
            details_json=json.dumps({"email": payload.email}),
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    sess = create_user_session(db, user)
    response.set_cookie(
        key=settings.session_cookie_name,
        value=sess.id,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite=settings.session_cookie_samesite,
        max_age=settings.session_max_age_seconds,
        path="/",
    )
    record_audit(
        db,
        action="auth.login",
        resource_type="user",
        resource_id=user.id,
        outcome="success",
        actor_user_id=user.id,
        actor_role=user.role,
        request_id=getattr(request.state, "request_id", None),
    )
    return AuthResponse(user=_user_out(user), csrf_token=sess.csrf_token)


@router.post("/logout", response_model=MessageResponse, dependencies=[Depends(enforce_csrf)])
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    sess: DbSession = Depends(get_current_session),
    user: User = Depends(get_current_user),
):
    settings = get_settings()
    revoke_session(db, sess.id)
    response.delete_cookie(settings.session_cookie_name, path="/")
    record_audit(
        db,
        action="auth.logout",
        resource_type="user",
        resource_id=user.id,
        outcome="success",
        actor_user_id=user.id,
        actor_role=user.role,
        request_id=getattr(request.state, "request_id", None),
    )
    return MessageResponse(detail="Logged out")


@router.get("/me", response_model=AuthResponse)
def me(sess: DbSession = Depends(get_current_session), user: User = Depends(get_current_user)):
    return AuthResponse(user=_user_out(user), csrf_token=sess.csrf_token)
