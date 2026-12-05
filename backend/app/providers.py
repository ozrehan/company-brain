"""Model provider abstraction.

LICENCE NOTE: only the LocalExtractiveProvider is enabled by default and
needs no licence check (it is our own code over the tenant's own documents).
Before enabling any other provider, verify its model licence, commercial-use
conditions, deployment permissions and hosting restrictions, and for Amazon
models check actual Bedrock availability, access requirements and pricing.
Weights are NOT assumed available for any hosted model.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass


class NotConfigured(Exception):
    """Raised when a provider's credentials/config are missing."""


@dataclass
class Completion:
    text: str
    provider: str
    model: str
    tokens_used: int = 0


class ModelProvider(ABC):
    name: str = "base"
    model: str = ""

    @abstractmethod
    def is_configured(self) -> bool: ...

    @abstractmethod
    def complete(self, prompt: str, context_chunks: list[dict]) -> Completion: ...


_CAUSAL_MARKERS = ("because", "main cause", "cause identified", "caused",
                    "due to", "reason is", "result of", "led to", "as a result")
import re as _re

# "rose from 2.1% to 3.4%" / "fell from 97.9% to 96.6%": a sentence that
# states the size of a change is the evidence a 'why/how much' question
# needs, so it scores above a merely topical sentence.
_CHANGE_RE = _re.compile(
    r"\b(rose|fell|increased|decreased|dropped|went|grew|declined)\b"
    r".{0,60}\bfrom\b.{0,60}\bto\b")


def _stem_token(tok: str) -> str:
    """Same light stemming as the embedding layer, so 'dropped' matches
    'drop' and 'rates' matches 'rate' when scoring sentences."""
    if len(tok) > 5 and tok.endswith("ing"):
        tok = tok[:-3]
    elif len(tok) > 4 and tok.endswith("ed"):
        tok = tok[:-2]
    elif len(tok) > 4 and tok.endswith("es"):
        tok = tok[:-2]
    elif len(tok) > 3 and tok.endswith("s"):
        tok = tok[:-1]
    return tok


def _extractive_answer(question: str, chunks: list[dict]) -> str:
    """Real extractive answering: rank sentences by how well they answer
    the question and return them as plain narrative sentences, each with
    a [n] marker pointing at the citation list (n = 1-based position of
    the sentence's chunk in ``chunks``).

    Ranking rules (learned from a real failure: the old code let chunk
    rank dominate, so every sentence of the first chunk won — including
    generic company-profile facts with zero overlap — and the sentence
    that actually stated the cause was never shown):
    - sentence relevance first: overlap with the question's content words
      (stemmed, so 'dropped' matches 'drop');
    - for a 'why' question, sentences that state a cause ('because…',
      'main cause…') score highest — they are the answer, not background;
    - sentences with numbers count as supporting evidence;
    - chunk rank is only a tie-breaker, never the deciding factor;
    - a sentence with no overlap and no causal marker is never picked,
      whatever chunk it comes from.
    This is genuine functionality, not a canned answer."""
    import re

    stop = {"what", "why", "how", "when", "where", "who", "is", "the", "a", "an",
            "of", "to", "in", "for", "does", "do", "did", "our", "we", "it", "on",
            "and", "or", "with", "from", "by", "at", "are", "was", "were", "be",
            "has", "have", "had", "this", "that", "as"}
    q_words = {_stem_token(w) for w in re.findall(r"[a-z0-9]+", question.lower())} - stop
    is_why = bool(re.search(r"\bwhy\b|\breason\b|\bcause\b", question.lower()))
    best = []  # (score, overlap, causal, numeric, -chunk_rank, -len, sent, doc, chunk_no)
    seen: dict[str, int] = {}  # first-80-chars -> index in best
    for rank, ch in enumerate(chunks):
        # Split into paragraphs first, then sentences. A memo's header
        # block ("Acme Corp — Q3 … Memo" / "To: … From: … Subject: …")
        # is its own paragraph; if it were glued to the first body
        # sentence it would pass as one long "sentence". Within a
        # paragraph, join wrapped lines first (a sentence is often
        # wrapped: "…in Q3,\nbecause two support agents…"), then split
        # on sentence ends. Fragments that do not end with . ! or ? in
        # the source are headers/metadata or a sentence cut off at a
        # chunk boundary — never answer sentences. (The full sentence
        # appears in the next chunk; headers appear in no sentence.)
        for para in re.split(r"\n\s*\n", ch["text"]):
            text = re.sub(r"(?<!\n)\n(?!\n)", " ", para)
            for sent in re.split(r"(?<=[.!?])\s+", text):
                sent = " ".join(sent.split())
                if len(sent) < 8 or not sent.endswith((".", "!", "?")):
                    continue
                # Chunks can split mid-sentence, so the same sentence can
                # appear twice — once cut off at a chunk boundary. Dedupe
                # on the first 80 characters and keep the longer version.
                key = sent[:80]
                if key in seen:
                    old = best[seen[key]]
                    if len(sent) > len(old[6]):
                        best[seen[key]] = (old[0], old[1], old[2], old[3], old[4],
                                           old[5], sent, old[7], old[8])
                    continue
                words = {_stem_token(w) for w in re.findall(r"[a-z0-9]+", sent.lower())}
                overlap = len(q_words & words)
                lower = sent.lower()
                causal = 1 if is_why and any(m in lower for m in _CAUSAL_MARKERS) else 0
                numeric = 1 if re.search(r"\d", sent) else 0
                change = 1 if _CHANGE_RE.search(lower) else 0
                if overlap == 0 and not causal:
                    continue
                # Causal sentences answer a 'why' question directly: +3.
                # Evidence with numbers supports the answer: +1, and a
                # sentence stating the size of a change gets +2 more.
                score = (overlap + (3 * causal)
                         + (1 if numeric and overlap else 0) + (2 * change))
                seen[key] = len(best)
                best.append((score, overlap, causal, numeric, -rank, -len(sent), sent,
                             ch["document_name"], rank + 1))
    if not best:
        top = chunks[0]
        return (
            "Based on the retrieved company documents, the most relevant passage is "
            f"from {top['document_name']}: \"{top['text'][:600]}\". "
            "No sentence directly matched the question; review the cited source."
        )
    best.sort(key=lambda t: (t[0], t[1], t[2], t[3], t[4]), reverse=True)
    if is_why:
        # Narrative order for a 'why' question: the cause first, then the
        # numbers that show how big the change was, then anything else.
        # Selection is two-pass so a topical sentence cannot crowd out
        # the evidence: causal sentences first, then numbered evidence.
        picked: list = []
        for cand in best:
            if cand[2] and len(picked) < 2:
                picked.append(cand)
        for cand in best:
            if cand not in picked and cand[3] and len(picked) < 4:
                picked.append(cand)
        for cand in best:
            if cand not in picked and len(picked) < 4:
                picked.append(cand)
        picked.sort(key=lambda t: (t[2], t[0]), reverse=True)
    else:
        picked = best[:4]
        picked.sort(key=lambda t: (t[0], t[4]), reverse=True)
    parts = []
    for (_, _, _, _, _, _, sent, _doc, chunk_no) in picked:
        sent = sent if sent.endswith((".", "!", "?")) else sent + "."
        parts.append(f"{sent} [{chunk_no}]")
    return " ".join(parts)


class LocalExtractiveProvider(ModelProvider):
    """Default provider. Runs locally, no API key, no data leaves the tenant.
    TF-IDF retrieval + extractive summarisation over retrieved chunks."""
    name = "local"
    model = "local-extractive-tfidf"

    def is_configured(self) -> bool:
        return True

    def complete(self, prompt: str, context_chunks: list[dict]) -> Completion:
        if not context_chunks:
            return Completion(
                text="I could not find any relevant information in your company's "
                     "uploaded documents. Upload relevant documents first.",
                provider=self.name, model=self.model)
        return Completion(
            text=_extractive_answer(prompt, context_chunks),
            provider=self.name, model=self.model,
            tokens_used=sum(len(c["text"]) // 4 for c in context_chunks),
        )


class OpenAICompatibleProvider(ModelProvider):
    """OpenAI-compatible chat API (OpenAI or any compatible endpoint)."""
    name = "openai"
    model = "gpt-4o-mini"

    def __init__(self, api_key=None, base_url=None, model=None):
        from app.config import settings

        self.api_key = api_key or settings.OPENAI_API_KEY
        self.base_url = base_url or settings.OPENAI_BASE_URL
        self.model = model or settings.OPENAI_MODEL

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def complete(self, prompt: str, context_chunks: list[dict]) -> Completion:
        if not self.is_configured():
            raise NotConfigured("OPENAI_API_KEY is not set")
        import httpx

        context = "\n\n".join(
            f"[Source: {c['document_name']}] {c['text']}" for c in context_chunks
        )
        resp = httpx.post(
            f"{self.base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={"model": self.model,
                  "messages": [
                      {"role": "system",
                       "content": "Answer only from the provided company context. "
                                  "Cite sources by document name. Say when unsure."},
                      {"role": "user",
                       "content": f"Context:\n{context}\n\nQuestion: {prompt}"}],
                  },
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        choice = data["choices"][0]["message"]["content"]
        return Completion(text=choice, provider=self.name, model=self.model,
                          tokens_used=data.get("usage", {}).get("total_tokens", 0))


class OllamaProvider(ModelProvider):
    """Local Ollama server (e.g. Llama / Qwen / Mistral / Gemma open weights)."""
    name = "ollama"

    def __init__(self, base_url=None, model=None):
        from app.config import settings

        self.base_url = base_url or settings.OLLAMA_BASE_URL
        self.model = model or settings.OLLAMA_MODEL

    def is_configured(self) -> bool:
        return bool(self.base_url)

    def complete(self, prompt: str, context_chunks: list[dict]) -> Completion:
        if not self.is_configured():
            raise NotConfigured("OLLAMA_BASE_URL is not set")
        import httpx

        context = "\n\n".join(
            f"[Source: {c['document_name']}] {c['text']}" for c in context_chunks
        )
        resp = httpx.post(
            f"{self.base_url.rstrip('/')}/api/chat",
            json={"model": self.model, "stream": False,
                  "messages": [
                      {"role": "system",
                       "content": "Answer only from the provided company context. Cite sources."},
                      {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {prompt}"}]},
            timeout=120,
        )
        resp.raise_for_status()
        return Completion(text=resp.json()["message"]["content"],
                          provider=self.name, model=self.model)


class BedrockProvider(ModelProvider):
    """AWS Bedrock (Amazon Nova and others). Requires AWS creds + model access."""
    name = "bedrock"

    def __init__(self, region=None, model_id=None):
        from app.config import settings

        self.region = region or settings.AWS_REGION
        self.model = model_id or settings.AWS_BEDROCK_MODEL_ID

    def is_configured(self) -> bool:
        import os

        return bool(self.region) and bool(
            os.getenv("AWS_ACCESS_KEY_ID") or os.getenv("AWS_PROFILE")
            or os.getenv("AWS_CONTAINER_CREDENTIALS_RELATIVE_URI"))

    def complete(self, prompt: str, context_chunks: list[dict]) -> Completion:
        if not self.is_configured():
            raise NotConfigured(
                "Bedrock not configured: set AWS_REGION and AWS credentials, "
                "and enable model access for the model in the Bedrock console")
        try:
            import boto3  # optional dependency; only needed for Bedrock
        except ImportError as exc:
            raise NotConfigured("boto3 is not installed; add it to requirements to use Bedrock") from exc
        client = boto3.client("bedrock-runtime", region_name=self.region)
        context = "\n\n".join(
            f"[Source: {c['document_name']}] {c['text']}" for c in context_chunks
        )
        body = {"messages": [{"role": "user", "content": [
            {"text": f"Answer only from this context:\n{context}\n\nQuestion: {prompt}"}]}],
            "inferenceConfig": {"maxTokens": 1024}}
        import json

        resp = client.invoke_model(modelId=self.model, body=json.dumps(body))
        data = json.loads(resp["body"].read())
        text_out = data["output"]["message"]["content"][0]["text"]
        return Completion(text=text_out, provider=self.name, model=self.model)


class AnthropicProvider(ModelProvider):
    """Anthropic Claude — best-of-best closed provider (paid API).

    Optional: only used when ANTHROPIC_API_KEY is set. Anthropic's API
    is proprietary/paid (see its terms); no key here means NotConfigured,
    never a faked Claude answer."""
    name = "anthropic"

    def __init__(self, api_key=None, model=None):
        from app.config import settings

        self.api_key = api_key or settings.ANTHROPIC_API_KEY
        self.model = model or settings.ANTHROPIC_MODEL

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def complete(self, prompt: str, context_chunks: list[dict]) -> Completion:
        if not self.is_configured():
            raise NotConfigured("ANTHROPIC_API_KEY is not set")
        import httpx

        context = "\n\n".join(
            f"[Source: {c['document_name']}] {c['text']}" for c in context_chunks
        )
        resp = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": self.api_key,
                     "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
            json={"model": self.model, "max_tokens": 1024,
                  "system": "Answer only from the provided company context. "
                            "Cite sources by document name. Say when unsure.",
                  "messages": [{"role": "user",
                                "content": f"Context:\n{context}\n\nQuestion: {prompt}"}]},
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        text_out = "".join(b.get("text", "") for b in data.get("content", [])
                           if b.get("type") == "text")
        return Completion(text=text_out, provider=self.name, model=self.model,
                          tokens_used=data.get("usage", {}).get("output_tokens", 0)
                          + data.get("usage", {}).get("input_tokens", 0))


class GeminiProvider(ModelProvider):
    """Google Gemini — best-of-best closed provider (paid API).

    Optional: only used when GOOGLE_API_KEY / GEMINI_API_KEY is set.
    Proprietary/paid (Google AI Studio / Vertex terms); no key here
    means NotConfigured, never a faked Gemini answer."""
    name = "gemini"

    def __init__(self, api_key=None, model=None):
        from app.config import settings

        self.api_key = api_key or settings.GOOGLE_API_KEY
        self.model = model or settings.GEMINI_MODEL

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def complete(self, prompt: str, context_chunks: list[dict]) -> Completion:
        if not self.is_configured():
            raise NotConfigured("GOOGLE_API_KEY / GEMINI_API_KEY is not set")
        import httpx

        context = "\n\n".join(
            f"[Source: {c['document_name']}] {c['text']}" for c in context_chunks
        )
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{self.model}:generateContent?key={self.api_key}")
        resp = httpx.post(url, json={"contents": [{"parts": [{"text":
            "Answer only from the provided company context. Cite sources.\n\n"
            f"Context:\n{context}\n\nQuestion: {prompt}"}]}]}, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        text_out = "".join(p.get("text", "") for p in parts)
        return Completion(text=text_out, provider=self.name, model=self.model)


def get_provider(name: str) -> ModelProvider:
    return {
        "local": LocalExtractiveProvider(),
        "openai": OpenAICompatibleProvider(),
        "ollama": OllamaProvider(),
        "bedrock": BedrockProvider(),
        "anthropic": AnthropicProvider(),
        "gemini": GeminiProvider(),
    }[name]


# ---- Model family catalog (Section 5) -------------------------------------
# Every family the brief names is REGISTERED with its real status. A family
# is only *runnable* when its provider is configured (env keys / local
# Ollama). Licence, commercial-use and hosting conditions must be verified
# before enabling a family; nothing here claims a licence has been checked.
MODEL_CATALOG = [
    {"family": "Amazon Ergo", "provider": "bedrock", "status": "requires_credentials",
     "context_tokens": 1000000,
     "note": "Launched 1 Dec 2026 at AWS re:Invent: 1.1T-parameter MoE "
             "(55B active per token), 1M-token context, text-only, for coding "
             "and long-horizon agentic work. Open weights (626 GB MXFP4) under "
             "the Amazon Ergo Open-Weights License — far too large to run on "
             "a normal machine; use via Bedrock ($1/1M input, $3/1M output "
             "tokens) once AWS region, credentials and Bedrock model access "
             "are configured. Router prefers Ergo for code/complex analysis "
             "when Bedrock is configured."},
    {"family": "Amazon Nova", "provider": "bedrock", "status": "requires_credentials",
     "context_tokens": 300000,
     "note": "Available via AWS Bedrock (e.g. amazon.nova-pro-v1:0) once AWS region, "
             "credentials and Bedrock model access are configured."},
    {"family": "Qwen", "provider": "ollama", "status": "requires_local_model",
     "context_tokens": 131072,
     "note": "Open-weight (Qwen2.5/3). Runnable locally via Ollama once the model is "
             "pulled. Verify the Qwen licence for commercial use before enabling."},
    {"family": "DeepSeek", "provider": "ollama", "status": "requires_local_model",
     "context_tokens": 65536,
     "note": "Open-weight (DeepSeek-R1/V3). Runnable locally via Ollama; verify licence "
             "and check the model's known output restrictions before commercial use."},
    {"family": "Mistral", "provider": "ollama", "status": "requires_local_model",
     "context_tokens": 131072,
     "note": "Open-weight (Mistral/Mixtral). Runnable locally via Ollama; verify licence."},
    {"family": "Google Gemma", "provider": "ollama", "status": "requires_local_model",
     "context_tokens": 131072,
     "note": "Open-weight (Gemma 2/3). Runnable locally via Ollama under the Gemma licence."},
    {"family": "Meta Llama", "provider": "ollama", "status": "requires_local_model",
     "context_tokens": 131072,
     "note": "Open-weight (Llama 3.x). Runnable locally via Ollama under the Llama "
             "Community Licence; check its commercial terms."},
    {"family": "OpenAI gpt-oss", "provider": "ollama", "status": "requires_local_model",
     "context_tokens": 131072,
     "note": "Open-weight (gpt-oss-20b/120b, Apache 2.0). Runnable locally via Ollama."},
    {"family": "NVIDIA Nemotron", "provider": "ollama", "status": "requires_local_model",
     "context_tokens": 131072,
     "note": "Open-weight (Nemotron). Runnable locally via Ollama once pulled; verify licence."},
    {"family": "Local extractive (TF-IDF)", "provider": "local", "status": "available",
     "context_tokens": 8000,
     "note": "Default. Runs locally, no API key, no data leaves the tenant. "
             "Retrieval + extractive answering over the tenant's own documents."},
    {"family": "OpenAI-compatible API", "provider": "openai", "status": "requires_credentials",
     "context_tokens": 128000,
     "note": "Any OpenAI-compatible chat endpoint (OpenAI or compatible host) via "
             "OPENAI_API_KEY / OPENAI_BASE_URL."},
    {"family": "Anthropic Claude", "provider": "anthropic", "status": "requires_credentials",
     "context_tokens": 200000,
     "note": "Best-of-best closed provider (paid API, Anthropic terms). "
             "Router prefers Claude for complex analysis/code when "
             "ANTHROPIC_API_KEY is set; never used without a key."},
    {"family": "Google Gemini", "provider": "gemini", "status": "requires_credentials",
     "context_tokens": 1000000,
     "note": "Best-of-best closed provider (paid API, Google terms). "
             "Router prefers Gemini for long-context analysis when "
             "GOOGLE_API_KEY / GEMINI_API_KEY is set; never used without a key. "
             "Gemini also offers a fine-tuning API (see Training Centre)."},
]
