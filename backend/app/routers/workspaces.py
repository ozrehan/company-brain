from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import security
from app.audit import audit
from app.database import get_db
from app.models import Membership, User, Workspace
from app.schemas import MemberIn, WorkspaceIn, WorkspaceOut

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.post("", response_model=WorkspaceOut, status_code=201)
def create_workspace(data: WorkspaceIn, user: User = Depends(security.get_current_user),
                     db: Session = Depends(get_db)):
    ws = Workspace(name=data.name, industry=data.industry,
                   description=data.description, created_by=user.id)
    db.add(ws)
    db.commit()
    db.add(Membership(user_id=user.id, workspace_id=ws.id, role="owner"))
    db.commit()
    audit(db, "workspace.create", tenant_id=ws.id, user_id=user.id, detail={"name": ws.name})
    return WorkspaceOut(id=ws.id, name=ws.name, industry=ws.industry,
                        description=ws.description, role="owner", is_demo=bool(ws.is_demo))


@router.get("", response_model=list[WorkspaceOut])
def list_workspaces(user: User = Depends(security.get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Membership, Workspace).join(
        Workspace, Workspace.id == Membership.workspace_id).filter(
        Membership.user_id == user.id).all()
    return [WorkspaceOut(id=w.id, name=w.name, industry=w.industry,
                         description=w.description, role=m.role, is_demo=bool(w.is_demo)) for m, w in rows]


@router.get("/{workspace_id}", response_model=WorkspaceOut)
def get_workspace(workspace_id: str, user: User = Depends(security.get_current_user),
                  db: Session = Depends(get_db)):
    m = security.require_membership(workspace_id, user, db)
    ws = db.query(Workspace).filter(Workspace.id == workspace_id).first()
    return WorkspaceOut(id=ws.id, name=ws.name, industry=ws.industry,
                        description=ws.description, role=m.role, is_demo=bool(ws.is_demo))


@router.get("/{workspace_id}/members")
def list_members(workspace_id: str, user: User = Depends(security.get_current_user),
                 db: Session = Depends(get_db)):
    """List workspace members (any member may view; emails are workspace-internal)."""
    security.require_membership(workspace_id, user, db)
    rows = (db.query(Membership, User).join(User, User.id == Membership.user_id)
            .filter(Membership.workspace_id == workspace_id)
            .order_by(Membership.created_at).all())
    return [{"user_id": u.id, "email": u.email, "full_name": u.full_name,
             "role": m.role, "joined_at": m.created_at.isoformat()}
            for m, u in rows]


@router.post("/{workspace_id}/members", status_code=201)
def invite_member(workspace_id: str, data: MemberIn,
                  user: User = Depends(security.get_current_user), db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    target = db.query(User).filter(User.email == data.email).first()
    if not target:
        raise HTTPException(status_code=404, detail="No user with that email has registered")
    existing = db.query(Membership).filter(
        Membership.workspace_id == workspace_id, Membership.user_id == target.id).first()
    if existing:
        raise HTTPException(status_code=400, detail="User is already a member")
    db.add(Membership(user_id=target.id, workspace_id=workspace_id, role=data.role))
    db.commit()
    audit(db, "workspace.invite", tenant_id=workspace_id, user_id=user.id,
          detail={"invited": data.email, "role": data.role})
    return {"invited": data.email, "role": data.role}
