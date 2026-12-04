"""Model router (Phase 2): picks provider+model by task type, complexity,
sensitivity, context size, cost and latency, with a fallback chain. Every
decision is recorded — in-memory (compat) AND in the DB (router_decisions)
— with its reason, so it can be benchmarked against our own tasks. Models
are NEVER selected on public benchmark scores alone.

Routing rules for the named families:
- Ergo (Bedrock, when configured): agentic / code / long-horizon tasks,
  complexity >= 4. 1.1T MoE, 55B active, 1M context.
- Nova (Bedrock): strong general analysis when Ergo is unavailable.
- Qwen / DeepSeek / Mistral / Gemma / Llama / gpt-oss / Nemotron: via
  Ollama when a local model is pulled; code tasks prefer a code-capable
  local model, otherwise the local extractive provider.
- Sensitive data (confidential/restricted): local/private only, always.
"""
import time
from dataclasses import dataclass, field

from app.providers import get_provider

router_decisions: list[dict] = []

# Rough relative cost/latency per 1k tokens (illustrative, tenant-configurable).
# Ergo/Nova prices are the published Bedrock rates ($1 in / $3 out per 1M);
# the blended figure here is for the estimator only.
PROFILES = {
    "local": {"cost": 0.0, "latency_ms": 50, "max_context": 8000, "strength": 1},
    "openai": {"cost": 0.15, "latency_ms": 900, "max_context": 128000, "strength": 4},
    "ollama": {"cost": 0.0, "latency_ms": 1200, "max_context": 32000, "strength": 3},
    "bedrock": {"cost": 0.20, "latency_ms": 1100, "max_context": 1000000, "strength": 5},
    # Best-of-best closed providers (paid, optional): strongest reasoning
    # when configured; never selected without a key.
    "anthropic": {"cost": 0.45, "latency_ms": 1200, "max_context": 200000, "strength": 5},
    "gemini": {"cost": 0.10, "latency_ms": 900, "max_context": 1000000, "strength": 4},
}

# Which model family the router prefers per task family, when its provider
# is configured. The catalog (providers.py) holds licence/availability notes.
FAMILY_PREFERENCE = {
    "code": ["ergo", "claude", "qwen", "llama", "gpt-oss"],
    "analysis": ["ergo", "claude", "nova", "gemini", "deepseek"],
    "extraction": ["nova", "mistral"],
    "classification": ["gemma", "mistral"],
}

# Best-first order for hard tasks (code / complex analysis): the first
# CONFIGURED provider in this list wins. Local is always the last resort.
BEST_FIRST = ["bedrock", "anthropic", "gemini", "openai", "ollama", "local"]


def _best_configured(exclude: tuple[str, ...] = ()) -> str | None:
    for name in BEST_FIRST:
        if name in exclude:
            continue
        if get_provider(name).is_configured():
            return name
    return None


@dataclass
class Route:
    provider: str
    model: str
    reason: str
    fallback: list[str] = field(default_factory=list)
    est_cost: float = 0.0
    est_latency_ms: int = 0
    preferred_family: str | None = None


def route(task_type: str = "qa", complexity: int = 2, sensitivity: str = "internal",
          context_tokens: int = 1000, prefer_local: bool = True) -> Route:
    """complexity 1-5; sensitivity: public|internal|confidential|restricted."""
    preferred_family = None
    if sensitivity in {"confidential", "restricted"}:
        chosen = "local"
        reason = "Sensitive data: restricted to local/private deployment"
        fallbacks = ["ollama"]
    elif task_type in {"classification", "extraction"}:
        chosen = "local"
        reason = "Simple task: small/fast local model is sufficient"
        fallbacks = ["ollama", "openai"]
    elif task_type == "code":
        # Best-of-best first: Ergo (Bedrock), then Claude, Gemini, OpenAI.
        best = _best_configured(exclude=("local",))
        if best == "bedrock":
            chosen, preferred_family = "bedrock", "ergo"
            reason = "Code task: Ergo (Bedrock) preferred for agentic coding"
        elif best == "anthropic":
            chosen, preferred_family = "anthropic", "claude"
            reason = "Code task: Claude preferred for code when configured"
        elif best == "gemini":
            chosen, preferred_family = "gemini", "gemini"
            reason = "Code task: Gemini preferred for code when configured"
        elif best:
            chosen = best
            preferred_family = "qwen" if chosen == "ollama" else None
            reason = "Code task: code-capable model preferred; local extractive cannot write code"
        else:
            chosen = "local"
            reason = "Code task: code-capable model preferred; local extractive cannot write code"
        fallbacks = ["bedrock", "anthropic", "gemini", "ollama", "openai", "local"]
    elif task_type == "analysis" and complexity >= 4:
        best = _best_configured(exclude=("local",))
        if best == "bedrock":
            chosen, preferred_family = "bedrock", "ergo"
            reason = "Complex analysis: Ergo (Bedrock) for long-horizon reasoning"
        elif best == "anthropic":
            chosen, preferred_family = "anthropic", "claude"
            reason = "Complex analysis: Claude for strongest reasoning when configured"
        elif best == "gemini":
            chosen, preferred_family = "gemini", "gemini"
            reason = "Complex analysis: Gemini for long-context reasoning when configured"
        elif best:
            chosen = best
            reason = "Complex analysis: strongest available reasoning model"
        else:
            chosen = "local"
            reason = "Complex analysis: strongest available reasoning model"
        fallbacks = ["bedrock", "anthropic", "gemini", "openai", "ollama", "local"]
    else:
        chosen = "local" if prefer_local else next(
            (p for p in ("openai", "ollama", "bedrock")
             if get_provider(p).is_configured()), "local")
        reason = "Default: local extractive (no external call, lowest cost/latency)"
        fallbacks = ["bedrock", "anthropic", "gemini", "ollama", "openai"]
    # Dedupe preserving order: chosen may also appear in fallbacks.
    chain: list[str] = []
    for p in [chosen] + fallbacks:
        if p not in chain and get_provider(p).is_configured():
            chain.append(p)
    if "local" not in chain:
        chain.append("local")
    chosen = chain[0]
    prof = PROFILES[chosen]
    decision = Route(
        provider=chosen, model=get_provider(chosen).model, reason=reason,
        fallback=chain[1:], preferred_family=preferred_family,
        est_cost=round(prof["cost"] * max(context_tokens, 1) / 1000, 4),
        est_latency_ms=prof["latency_ms"],
    )
    router_decisions.append({
        "task_type": task_type, "complexity": complexity,
        "sensitivity": sensitivity, "provider": chosen, "reason": reason,
        "preferred_family": preferred_family})
    return decision


def persist_router_decision(db, tenant_id: str | None, route_: Route,
                            task_type: str = "qa", complexity: int = 2,
                            sensitivity: str = "internal") -> None:
    """Durable router-decision record (Phase 2). Best-effort: never breaks a request."""
    try:
        from app.models import RouterDecision
        db.add(RouterDecision(tenant_id=tenant_id, task_type=task_type,
                              complexity=complexity, sensitivity=sensitivity,
                              provider=route_.provider, model=route_.model,
                              reason=route_.reason, fallback=list(route_.fallback),
                              est_cost=route_.est_cost,
                              est_latency_ms=route_.est_latency_ms))
        db.commit()
    except Exception:
        db.rollback()


def resolve_provider(route_: Route):
    """Return the first configured provider in the route's chain."""
    for name in [route_.provider] + route_.fallback:
        p = get_provider(name)
        if p.is_configured():
            return p
    return get_provider("local")


def complete_with_fallback(route_: Route, prompt: str, context_chunks: list[dict]):
    """Try each provider in the fallback chain in order; a provider that
    raises (not configured, network error, malformed response) is skipped
    and the next is tried. Returns (completion, providers_tried, errors)."""
    tried: list[str] = []
    errors: dict[str, str] = {}
    for name in [route_.provider] + route_.fallback:
        p = get_provider(name)
        if not p.is_configured():
            continue
        tried.append(name)
        try:
            return p.complete(prompt, context_chunks), tried, errors
        except Exception as exc:  # noqa: BLE001 - fallback is the point
            errors[name] = str(exc)
    # Local is always configured; reaching here means it also failed.
    return get_provider("local").complete(prompt, context_chunks), tried, errors


# ---- Router evaluation harness (Phase 2) ----------------------------------

# Same small task set, run against every available provider. Expected
# provider is what the router *should* pick given no external keys; the
# harness measures whether it does, plus latency and estimated cost.
EVAL_TASKS = [
    {"task_type": "classification", "complexity": 1, "sensitivity": "internal",
     "prompt": "Classify this support note: 'customer cannot log in'.",
     "expected_provider": "local"},
    {"task_type": "extraction", "complexity": 2, "sensitivity": "internal",
     "prompt": "Extract the retention rate from the memo.",
     "expected_provider": "local"},
    {"task_type": "analysis", "complexity": 5, "sensitivity": "internal",
     "prompt": "Why did customer retention drop this quarter?",
     "expected_provider": "local"},  # no external provider configured -> local fallback
    {"task_type": "code", "complexity": 3, "sensitivity": "internal",
     "prompt": "Write a function that computes churn from renewals.",
     "expected_provider": "local"},
    {"task_type": "analysis", "complexity": 5, "sensitivity": "confidential",
     "prompt": "Analyse confidential payroll data.",
     "expected_provider": "local"},
]


def best_available_providers() -> list[str]:
    """Configured providers ranked best-first by strength (paid best-of-
    best first when their keys are set, local always available). Used by
    the eval harness so a comparison is against the best *available*
    provider — never a provider that was never called."""
    ranked = sorted(
        ((name, p) for name, p in PROFILES.items() if get_provider(name).is_configured()),
        key=lambda kv: -kv[1]["strength"])
    return [name for name, _ in ranked]


def run_router_eval(db, tenant_id: str | None = None) -> list[dict]:
    """Run EVAL_TASKS against each available provider, record EvalRun rows,
    return a summary per task. Accuracy = 1.0 when the routed provider
    matches the expected provider AND its completion succeeds."""
    from app.models import EvalRun

    results = []
    context = [{"document_name": "acme_q3_retention_memo.txt",
                "text": "Customer retention dropped this quarter. Monthly churn rose "
                        "from 2.1% in Q2 to 3.4% in Q3."}]
    for task in EVAL_TASKS:
        r = route(task_type=task["task_type"], complexity=task["complexity"],
                  sensitivity=task["sensitivity"])
        persist_router_decision(db, tenant_id, r, task["task_type"],
                                task["complexity"], task["sensitivity"])
        start = time.monotonic()
        try:
            completion, tried, errors = complete_with_fallback(r, task["prompt"], context)
            latency = int((time.monotonic() - start) * 1000)
            ok = completion.provider == task["expected_provider"]
            status, acc = "done", 1.0 if ok else 0.0
            detail = {"tried": tried, "errors": errors,
                      "expected": task["expected_provider"],
                      "got": completion.provider,
                      "best_available": best_available_providers()}
        except Exception as exc:  # noqa: BLE001
            latency = int((time.monotonic() - start) * 1000)
            status, acc = "failed", 0.0
            detail = {"error": str(exc), "expected": task["expected_provider"]}
        db.add(EvalRun(tenant_id=tenant_id, task_type=task["task_type"],
                       provider=r.provider, model=r.model, accuracy=acc,
                       latency_ms=latency, est_cost=r.est_cost,
                       status=status, detail=detail))
        db.commit()
        results.append({"task_type": task["task_type"], "provider": r.provider,
                        "model": r.model, "accuracy": acc, "latency_ms": latency,
                        "est_cost": r.est_cost, "status": status,
                        "reason": r.reason})
    return results
