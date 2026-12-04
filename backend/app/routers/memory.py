"""Persistent memory API: search facts, list entities + relationships."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import memory as mem
from app import security
from app.database import get_db
from app.models import Entity, MemoryFact, Relationship, User
from app.schemas import MemoryFactIn

router = APIRouter(prefix="/workspaces/{workspace_id}/memory", tags=["memory"])


@router.get("/search")
def search_memory(workspace_id: str, q: str = "",
                  user: User = Depends(security.get_current_user),
                  db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    facts = mem.search_facts(db, workspace_id, q)
    return [{"id": f.id, "kind": f.kind, "content": f.content,
             "source_type": f.source_type, "source_name": f.source_name,
             "confidence": f.confidence, "version": f.version,
             "created_at": f.created_at.isoformat()} for f in facts]


@router.post("/facts", status_code=201)
def add_fact(workspace_id: str, data: MemoryFactIn,
             user: User = Depends(security.get_current_user),
             db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    f = mem.record_fact(db, workspace_id, kind=data.kind, content=data.content,
                        source_type="user", source_id=user.id,
                        source_name=user.full_name, confidence=data.confidence)
    return {"id": f.id, "kind": f.kind, "content": f.content}


@router.get("/graph")
def get_graph(workspace_id: str, user: User = Depends(security.get_current_user),
              db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return mem.graph_for_workspace(db, workspace_id)


@router.get("/entities/{name}")
def entity_neighbours(workspace_id: str, name: str,
                      user: User = Depends(security.get_current_user),
                      db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    result = mem.neighbours(db, workspace_id, name)
    if result["entity"] is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Entity not found")
    return result


@router.get("/conflicts")
def get_conflicts(workspace_id: str, user: User = Depends(security.get_current_user),
                  db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return [{"id": c.id, "topic": c.topic, "detail": c.detail,
             "source_a": c.source_a, "source_b": c.source_b,
             "resolved": c.resolved,
             "created_at": c.created_at.isoformat()}
            for c in mem.list_conflicts(db, workspace_id)]


@router.get("/entities")
def list_entities(workspace_id: str, user: User = Depends(security.get_current_user),
                  db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    ents = db.query(Entity).filter(Entity.tenant_id == workspace_id).all()
    rels = db.query(Relationship).filter(Relationship.tenant_id == workspace_id).all()
    by_id = {e.id: e.name for e in ents}
    return {
        "entities": [{"id": e.id, "name": e.name, "type": e.entity_type,
                      "confidence": e.confidence} for e in ents],
        "relationships": [{"subject": by_id.get(r.subject_id), "relation": r.relation,
                           "object": by_id.get(r.object_id)} for r in rels],
    }


@router.get("/facts")
def list_facts(workspace_id: str, user: User = Depends(security.get_current_user),
               db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    facts = (db.query(MemoryFact).filter(MemoryFact.tenant_id == workspace_id)
             .order_by(MemoryFact.created_at.desc()).limit(100).all())
    return [{"id": f.id, "kind": f.kind, "content": f.content,
             "source_type": f.source_type, "source_name": f.source_name,
             "confidence": f.confidence, "created_at": f.created_at.isoformat()}
            for f in facts]
