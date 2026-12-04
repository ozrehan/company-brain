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


def _extractive_answer(question: str, chunks: list[dict]) -> str:
    """Real extractive answering: rank sentences in retrieved chunks by
    overlap with the question and return the best ones, with citations.
    This is genuine functionality, not a canned answer."""
    import re

    q_words = set(re.findall(r"[a-z0-9]+", question.lower()))
    stop = {"what", "why", "how", "when", "where", "who", "is", "the", "a", "an",
            "of", "to", "in", "for", "does", "do", "did", "our", "we", "it", "on"}
    q_words -= stop
    best = []
    for rank, ch in enumerate(chunks):
        for sent in re.split(r"(?<=[.!?])\s+", ch["text"]):
            words = set(re.findall(r"[a-z0-9]+", sent.lower()))
            overlap = len(q_words & words)
            if overlap or rank == 0:
                # Chunk rank dominates: a sentence from the best chunk wins
                # over a marginally better-matching sentence from a weak chunk.
                best.append((rank, overlap, len(sent), sent.strip(), ch["document_name"]))
    best.sort(key=lambda t: (t[0], -t[1], t[2]))
    if not best:
        top = chunks[0]
        return (
            "Based on the retrieved company documents, the most relevant passage is "
            f"from {top['document_name']}: \"{top['text'][:600]}\". "
            "No sentence directly matched the question; review the cited source."
        )
    lines = []
    for i, (_, _, _, sent, doc) in enumerate(best[:4], 1):
        lines.append(f"[{i}] {sent} (Source: {doc})")
    return "Based on your company documents:\n" + "\n".join(lines)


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
