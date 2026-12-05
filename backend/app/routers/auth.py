from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import demo as demo_mod
from app import security
from app.audit import audit
from app.database import get_db
from app.models import User
from app.schemas import DemoOut, LoginIn, RegisterIn, TokenOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenOut, status_code=201)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    # The demo email domain is reserved for mint-on-demand demo accounts;
    # nobody may register (or squat) an address on it.
    if data.email.lower().endswith("@" + demo_mod.DEMO_EMAIL_DOMAIN):
        raise HTTPException(status_code=400, detail="That email domain is reserved for demo sessions")
    if db.query(User).filter(User.email == data.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(email=data.email, full_name=data.full_name,
                password_hash=security.hash_password(data.password))
    db.add(user)
    db.commit()
    audit(db, "auth.register", user_id=user.id, detail={"email": data.email})
    return TokenOut(access_token=security.create_token(user.id), user_id=user.id, email=user.email)


@router.post("/login", response_model=TokenOut)
def login(data: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == data.email).first()
    if not user or user.is_demo or not security.verify_password(data.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    audit(db, "auth.login", user_id=user.id)
    return TokenOut(access_token=security.create_token(user.id), user_id=user.id, email=user.email)


@router.post("/demo", response_model=DemoOut, status_code=201)
def demo(db: Session = Depends(get_db)):
    """No-login demo session: mint a fresh demo user + its own seeded demo
    workspace and return a short-lived JWT scoped to that workspace only.
    No email, no password, no signup form. See app/demo.py for the safety
    rules (fresh workspace per click, 60-minute token, member role only,
    no password login for demo accounts)."""
    user, ws = demo_mod.create_demo_session(db)
    return DemoOut(access_token=demo_mod.create_demo_token(user), user_id=user.id,
                   email=user.email, workspace_id=ws.id, workspace_name=ws.name,
                   is_demo=True, expires_in_minutes=demo_mod.DEMO_TOKEN_EXPIRE_MINUTES)


@router.get("/me")
def me(user: User = Depends(security.get_current_user)):
    return {"id": user.id, "email": user.email, "full_name": user.full_name,
            "is_demo": bool(user.is_demo)}
