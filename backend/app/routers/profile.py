"""Company profile API (Phase 2): editable company context used by Brain Q&A."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import company_context as ctx
from app import security
from app.database import get_db
from app.models import User
from app.schemas import CompanyProfileIn

router = APIRouter(prefix="/workspaces/{workspace_id}/profile", tags=["profile"])


@router.get("")
def get_profile(workspace_id: str, user: User = Depends(security.get_current_user),
                db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    prof = ctx.get_profile(db, workspace_id)
    return ctx.profile_to_dict(prof) or {
        "industry": None, "mission": None, "products": [],
        "departments": [], "goals": [], "policies": [], "updated_at": None}


@router.put("")
def update_profile(workspace_id: str, data: CompanyProfileIn,
                   user: User = Depends(security.get_current_user),
                   db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    prof = ctx.upsert_profile(db, workspace_id, user.id, data.model_dump())
    return ctx.profile_to_dict(prof)


@router.get("/context")
def get_context(workspace_id: str, user: User = Depends(security.get_current_user),
                db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return ctx.build_company_context(db, workspace_id)
