"""Company profile / company context (Phase 2).

The profile is editable in Settings/Onboarding. Brain Q&A builds a compact
context block from it + the top graph entities + recent decisions — never
whole documents — and only cites the profile when the question actually
overlaps it.
"""
import re

from sqlalchemy.orm import Session

from app.models import CompanyProfile, Decision, Entity


def get_profile(db: Session, tenant_id: str) -> CompanyProfile | None:
    return db.query(CompanyProfile).filter(CompanyProfile.tenant_id == tenant_id).first()


def upsert_profile(db: Session, tenant_id: str, user_id: str, data: dict) -> CompanyProfile:
    prof = get_profile(db, tenant_id)
    if not prof:
        prof = CompanyProfile(tenant_id=tenant_id, updated_by=user_id)
        db.add(prof)
    for field in ("industry", "mission", "products", "departments", "goals", "policies"):
        if field in data and data[field] is not None:
            setattr(prof, field, data[field])
    prof.updated_by = user_id
    db.commit()
    return prof


def profile_to_dict(prof: CompanyProfile | None) -> dict | None:
    if not prof:
        return None
    return {"industry": prof.industry, "mission": prof.mission,
            "products": prof.products or [], "departments": prof.departments or [],
            "goals": prof.goals or [], "policies": prof.policies or [],
            "updated_at": prof.updated_at.isoformat() if prof.updated_at else None}


def build_company_context(db: Session, tenant_id: str) -> dict:
    """Compact context block: profile + top entities + recent decisions."""
    prof = get_profile(db, tenant_id)
    parts: list[str] = []
    if prof:
        if prof.industry:
            parts.append(f"Industry: {prof.industry}.")
        if prof.mission:
            parts.append(f"Mission: {prof.mission}")
        if prof.products:
            parts.append("Products: " + ", ".join(prof.products) + ".")
        if prof.departments:
            parts.append("Departments: " + ", ".join(prof.departments) + ".")
        if prof.goals:
            parts.append("Goals: " + "; ".join(prof.goals) + ".")
    ents = (db.query(Entity).filter(Entity.tenant_id == tenant_id)
            .order_by(Entity.confidence.desc()).limit(8).all())
    if ents:
        parts.append("Key entities: " + ", ".join(
            f"{e.name} ({e.entity_type})" for e in ents) + ".")
    decs = (db.query(Decision).filter(Decision.tenant_id == tenant_id)
            .order_by(Decision.created_at.desc()).limit(3).all())
    if decs:
        parts.append("Recent decisions: " + "; ".join(
            f"{d.title} -> {d.decision}" for d in decs) + ".")
    return {"text": " ".join(parts), "has_profile": prof is not None,
            "entity_count": len(ents), "decision_count": len(decs)}


def profile_matches_question(db: Session, tenant_id: str, question: str) -> bool:
    """Does the profile contain words from the question (products/goals)?"""
    prof = get_profile(db, tenant_id)
    if not prof:
        return False
    hay = " ".join([prof.industry or "", prof.mission or ""] +
                   list(prof.products or []) + list(prof.goals or [])).lower()
    q_words = {w for w in re.findall(r"[a-z0-9]+", question.lower()) if len(w) > 3}
    return bool(q_words & set(re.findall(r"[a-z0-9]+", hay)))


_GENERAL_COMPANY_PATTERNS = (
    r"\bwhat (is|are|does) (the|our|this) company\b",
    r"\bwhat (products|services)\b",
    r"\bwhat do we (do|sell|offer|provide|make)\b",
    r"\bwho (is|leads|runs|heads)\b",
    r"\bwhat is our (mission|industry|goal)",
    r"\bwhich departments\b",
    r"\btell me about (the|our) company\b",
    r"\babout (the|our) company\b",
)


def is_general_company_question(question: str) -> bool:
    """Is the question actually *about the company in general* — its
    products, industry, mission, departments, leaders — rather than a
    specific fact, event or cause that lives in a document?

    The distinction matters: the profile is background context, not an
    answer. A question like "Why did retention drop?" merely shares a
    word ("retention") with a profile goal, but the answer is in the
    memo — the profile must not be served up as the answer to it."""
    q = question.lower()
    if re.search(r"\bwhy\b|\bhow (did|do|does|come)\b|\bwhat (caused|happened)\b",
                 q):
        return False
    return any(re.search(p, q) for p in _GENERAL_COMPANY_PATTERNS)
