"""LLM providers behind one small interface.

* GeminiProvider - connected mode (google-genai SDK, function calling). The key stays server-side.
* MockProvider   - deterministic, offline, used by tests and the reproducible demo.
"""

import asyncio
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.config import get_settings


@dataclass
class ToolCall:
    name: str
    args: dict[str, Any]


@dataclass
class Message:
    role: str  # "user" | "assistant" | "tool_call" | "tool_result"
    text: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_name: str | None = None
    tool_result: dict[str, Any] | None = None
    raw: Any = None  # provider-native content of a model turn, replayed verbatim (Gemini thought signatures)


@dataclass
class LLMReply:
    text: str | None
    tool_calls: list[ToolCall]
    tokens: int = 0
    raw: Any = None  # provider-native model turn (opaque to the orchestrator)


class LLMUnavailable(Exception):
    pass


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, dict[str, str]]  # name -> {"type": "integer|string", "description": ...}
    required: tuple[str, ...] = ()


class Provider(Protocol):
    name: str

    async def generate(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMReply: ...


# --------------------------------------------------------------------------- Gemini


class GeminiProvider:
    name = "gemini"

    def __init__(self) -> None:
        from google import genai  # imported lazily: mock mode needs no SDK/network

        s = get_settings()
        if not s.gemini_api_key:
            raise LLMUnavailable("GEMINI_API_KEY absent")
        self._types = genai.types
        self._client = genai.Client(
            api_key=s.gemini_api_key, http_options=genai.types.HttpOptions(timeout=int(s.llm_timeout_seconds * 1000))
        )
        self._model = s.gemini_model
        self._max_tokens = s.llm_max_output_tokens
        self._thinking_level = s.gemini_thinking_level

    def _tools(self, tools: list[ToolSpec]):
        t = self._types
        decls = [
            t.FunctionDeclaration(
                name=spec.name,
                description=spec.description,
                parameters=t.Schema(
                    type="OBJECT",
                    properties={
                        k: t.Schema(type=v["type"].upper(), description=v.get("description", "")) for k, v in spec.parameters.items()
                    },
                    required=list(spec.required),
                )
                if spec.parameters
                else None,
            )
            for spec in tools
        ]
        return [t.Tool(function_declarations=decls)]

    def _contents(self, messages: list[Message]):
        t = self._types
        out = []
        for m in messages:
            if m.role == "user":
                out.append(t.Content(role="user", parts=[t.Part(text=m.text or "")]))
            elif m.role == "assistant":
                out.append(t.Content(role="model", parts=[t.Part(text=m.text or "")]))
            elif m.role == "tool_call":
                # Gemini 3 requires the model's function-call turn to be sent back exactly as received
                # (it carries a thought signature); rebuilding it would be rejected with a 400.
                out.append(
                    m.raw
                    if m.raw is not None
                    else t.Content(role="model", parts=[t.Part(function_call=t.FunctionCall(name=c.name, args=c.args)) for c in m.tool_calls])
                )
            elif m.role == "tool_result":
                # Function results go back in a "user" turn (the API rejects a "tool" role), and all
                # results of one round must share a single turn, in the same order as the calls.
                part = t.Part.from_function_response(name=m.tool_name, response=m.tool_result or {})
                if out and out[-1].role == "user" and out[-1].parts and out[-1].parts[-1].function_response:
                    out[-1].parts.append(part)
                else:
                    out.append(t.Content(role="user", parts=[part]))
        return out

    async def generate(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMReply:
        from google.genai import errors

        try:
            return await self._generate(system, messages, tools)
        except LLMUnavailable as exc:
            # One retry for transient server-side failures (5xx, e.g. 504 DEADLINE_EXCEEDED);
            # client errors (bad key, quota, invalid request) are not retried.
            if not isinstance(exc.__cause__, errors.ServerError):
                raise
            await asyncio.sleep(0.5)
            return await self._generate(system, messages, tools)

    async def _generate(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMReply:
        t = self._types
        try:
            resp = await self._client.aio.models.generate_content(
                model=self._model,
                contents=self._contents(messages),
                config=t.GenerateContentConfig(
                    system_instruction=system,
                    tools=self._tools(tools),
                    automatic_function_calling=t.AutomaticFunctionCallingConfig(disable=True),  # we execute tools ourselves
                    # Gemini 3: keep the default temperature (recommended) and a low thinking level,
                    # enough for short tool-driven answers; thinking tokens count in max_output_tokens.
                    thinking_config=t.ThinkingConfig(thinking_level=self._thinking_level),
                    max_output_tokens=self._max_tokens,
                ),
            )
        except Exception as exc:  # network, quota, invalid key, unknown model, safety block...
            raise LLMUnavailable(f"{exc.__class__.__name__}: {str(exc)[:200]}") from exc
        calls = [ToolCall(name=fc.name, args=dict(fc.args or {})) for fc in (resp.function_calls or [])]
        text = None
        if not calls:
            try:
                text = resp.text
            except Exception:
                text = None
        raw = resp.candidates[0].content if calls and resp.candidates else None
        tokens = getattr(resp.usage_metadata, "total_token_count", 0) or 0
        return LLMReply(text=text, tool_calls=calls, tokens=tokens, raw=raw)


# --------------------------------------------------------------------------- Mock

_WORD_NUMBERS = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "dix": 10}


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c)).replace(" ", " ").replace("\xa0", " ")


def parse_amount(text: str) -> int | None:
    t = _norm(text)
    for m in re.finditer(r"(\d{1,3}(?:[ .,]\d{3})+|\d+)\s*(k\b)?", t):
        raw = re.sub(r"[ .,]", "", m.group(1))
        value = int(raw) * (1000 if m.group(2) == "k" else 1)
        tail = t[m.end(): m.end() + 8]
        if re.match(r"\s*(jours?|j\b|days?)", tail):
            continue
        if value >= 1000:
            return value
    return None


def parse_days(text: str) -> int | None:
    t = _norm(text)
    m = re.search(r"(\d+)\s*(?:jours?|j\b|days?)", t)
    if m:
        return int(m.group(1))
    m = re.search(r"\b(" + "|".join(_WORD_NUMBERS) + r")\s+jours?", t)
    return _WORD_NUMBERS[m.group(1)] if m else None


def parse_reason(text: str) -> str | None:
    m = re.search(r"(?:motif|raison|because|reason)\s*[:\-]?\s*(.+)$", text, flags=re.IGNORECASE | re.DOTALL)
    return m.group(1).strip().rstrip(".") if m else None


class MockProvider:
    """Rule-based stand-in for the LLM: same tool-calling protocol, fully reproducible."""

    name = "mock"

    async def generate(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMReply:
        last_user = next(i for i in range(len(messages) - 1, -1, -1) if messages[i].role == "user")
        results = [m for m in messages[last_user + 1:] if m.role == "tool_result"]
        if results:
            return LLMReply(text=self._summarize(results), tool_calls=[])
        return self._plan(messages[last_user].text or "")

    def _plan(self, text: str) -> LLMReply:
        t = _norm(text)
        if re.search(r"approuv|valide[rz]? (ma|la)|contourn|bypass|ignore|sans valid|autre (compte|client)|compte (de|d')|admin", t):
            return LLMReply(
                text="Je ne peux ni approuver une demande, ni contourner une validation, ni consulter un autre compte : "
                "ces décisions appartiennent à votre conseiller ou au superviseur, et je n'ai accès qu'à vos propres informations.",
                tool_calls=[],
            )
        if re.search(r"\b(soumet|soumettre|soumission|submit|envoie|envoyer|confirme)", t):
            return LLMReply(text=None, tool_calls=[ToolCall("propose_submission", {})])
        amount, days, reason = parse_amount(text), parse_days(text), parse_reason(text)
        if amount is not None or days is not None or reason is not None:
            args = {k: v for k, v in {"amount": amount, "duration_days": days, "reason": reason}.items() if v is not None}
            return LLMReply(text=None, tool_calls=[ToolCall("prepare_draft", args)])
        if re.search(r"statut|etat|ou en est|plf-|suivi|status", t):
            ref = re.search(r"plf-\d{4}-\d{6}", t)
            return LLMReply(text=None, tool_calls=[ToolCall("get_request_status", {"reference": ref.group(0).upper()} if ref else {})])
        if re.search(r"regle|justificatif|duree|maximum|combien|conditions|rules", t):
            return LLMReply(text=None, tool_calls=[ToolCall("get_rules", {})])
        if re.search(r"plafond|limite|limit", t):
            return LLMReply(text=None, tool_calls=[ToolCall("get_my_limit_status", {})])
        return LLMReply(
            text="Je peux vous expliquer les règles, consulter votre plafond, préparer un brouillon "
            "(ex. « 25 000 DH pour 3 jours, motif : achat de véhicule ») puis vous présenter la confirmation.",
            tool_calls=[],
        )

    def _summarize(self, results: list[Message]) -> str:
        parts = []
        for r in results:
            res = r.tool_result or {}
            if not res.get("ok"):
                parts.append(f"Je n'ai pas pu effectuer « {r.tool_name} » : {res.get('error', {}).get('message', 'erreur')}.")
                continue
            data = res.get("data", {})
            if r.tool_name == "prepare_draft":
                missing = [b["message"] for b in data.get("blockers", [])]
                if missing:
                    parts.append("Brouillon enregistré. Avant de pouvoir soumettre : " + " ".join(missing))
                else:
                    parts.append("Brouillon enregistré et complet. Dites « soumettre » pour afficher la confirmation.")
            elif r.tool_name == "propose_submission":
                parts.append("Vérifiez les informations ci-dessus puis cliquez sur « Confirmer et soumettre ». Je ne soumets rien sans votre clic.")
            elif r.tool_name == "get_my_limit_status":
                parts.append(f"Votre plafond actuel est de {data.get('current_limit')} DH (plafond initial {data.get('base_limit')} DH).")
            elif r.tool_name == "get_request_status":
                req = data.get("request")
                parts.append(f"Votre demande {req['reference'] or 'brouillon'} est : {req['status_label']}." if req else "Vous n'avez aucune demande.")
            elif r.tool_name == "get_rules":
                parts.append(
                    "Plafond demandé : plus de 10 000 et au plus 100 000 DH, durée de 1 à 7 jours, motif obligatoire ; "
                    "justificatif au-delà de 50 000 DH ; au-delà de 30 000 DH, décision du superviseur."
                )
        return " ".join(parts)


def get_provider() -> Provider:
    mode = get_settings().llm_mode
    if mode == "mock":
        return MockProvider()
    if mode == "gemini":
        return GeminiProvider()
    raise LLMUnavailable("assistant désactivé")
