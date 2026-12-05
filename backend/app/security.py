"""Auth: bcrypt passwords, JWT, RBAC, tenant-context enforcement.

Tenant rule: the workspace id in a request is NEVER trusted on its own.
Every tenant-scoped endpoint resolves the caller's membership from the JWT
and rejects (403/404) when no membership exists for that workspace.
"""
import bcrypt
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Membership, User

ROLE_RANK = {"viewer": 1, "member": 2, "admin": 3, "owner": 4}
bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except Exception:
        return False


def create_token(user_id: str, expires_minutes: int | None = None,
                 demo: bool = False) -> str:
    """Issue a JWT. Demo tokens are short-lived (see app/demo.py) and carry
    a ``demo`` claim so get_current_user can verify the token matches the
    kind of user it was issued to — a demo claim must never ride on a real
    account, and a real token must never authenticate a demo account."""
    minutes = expires_minutes if expires_minutes is not None else settings.JWT_EXPIRE_MINUTES
    exp = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    return jwt.encode(
        {"sub": user_id, "exp": exp, "demo": demo},
        settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM,
    )


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    try:
        payload = jwt.decode(creds.credentials, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
        user_id = payload.get("sub")
        token_demo = bool(payload.get("demo", False))
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    user = db.query(User).filter(User.id == user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    # The token's demo claim must match the user it names. A demo token
    # presented for a real account (or vice versa) is rejected outright.
    if token_demo != bool(user.is_demo):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    return user


def require_membership(workspace_id: str, user: User, db: Session, min_role: str = "viewer") -> Membership:
    """Return the caller's membership or raise 404 (hides tenant existence)."""
    m = (
        db.query(Membership)
        .filter(Membership.workspace_id == workspace_id, Membership.user_id == user.id)
        .first()
    )
    if not m or ROLE_RANK.get(m.role, 0) < ROLE_RANK[min_role]:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    return m


def require_role(user: User, db: Session, workspace_id: str, min_role: str) -> Membership:
    return require_membership(workspace_id, user, db, min_role)
