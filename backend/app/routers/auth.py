from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import security
from app.audit import audit
from app.database import get_db
from app.models import User
from app.schemas import LoginIn, RegisterIn, TokenOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenOut, status_code=201)
def register(data: RegisterIn, db: Session = Depends(get_db)):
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
    if not user or not security.verify_password(data.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    audit(db, "auth.login", user_id=user.id)
    return TokenOut(access_token=security.create_token(user.id), user_id=user.id, email=user.email)


@router.get("/me")
def me(user: User = Depends(security.get_current_user)):
    return {"id": user.id, "email": user.email, "full_name": user.full_name}
