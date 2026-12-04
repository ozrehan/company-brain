from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import agents as registry
from app import security
from app.database import get_db
from app.models import User

router = APIRouter(prefix="/workspaces/{workspace_id}/agents", tags=["agents"])


@router.get("")
def list_agents(workspace_id: str, user: User = Depends(security.get_current_user),
                db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return registry.list_agents()
