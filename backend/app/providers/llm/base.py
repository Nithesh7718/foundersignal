import asyncio
import logging
from abc import abstractmethod
from collections.abc import Sequence
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.exceptions import ExternalProviderException
from app.providers.base import BaseProvider

logger = logging.getLogger(__name__)


class ExtractedSignal(BaseModel):
    category: str = Field(
        ..., description="Signal category (decision, commitment, blocker, progress)"
    )
    statement: str = Field(..., description="Concise statement of the fact or action")
    certainty: str = Field(..., description="'confirmed_fact', 'inferred', or 'unknown'")
    confidence: float | None = Field(
        None, ge=0.0, le=1.0, description="Extraction confidence score"
    )
    source_quote: str = Field(..., description="Verbatim source excerpt supporting this signal")
    source_speaker: str | None = Field(None, description="Speaker credited with this signal")
    suggested_action: str | None = Field(None, description="Recommended next step if applicable")
    owner: str | None = Field(None, description="Explicitly stated owner, or None")
    deadline: str | None = Field(None, description="Explicitly stated deadline, or None")
    timestamp_start: float | None = Field(None, description="Start timestamp if available")
    timestamp_end: float | None = Field(None, description="End timestamp if available")
    evidence_explanation: str | None = Field(
        None, description="Evidence-based justification linking signal to text"
    )
    item_type: str = Field(
        default="commitment",
        description=(
            "Type: commitment, decision, suggestion, question, completed_action, "
            "uncertain_statement"
        ),
    )


class GeminiCandidateSignal(BaseModel):
    statement: str = Field(
        ...,
        description="Concise statement/title of the action, commitment, or decision",
    )
    item_type: str = Field(
        ...,
        description=(
            "Classification: 'commitment', 'decision', 'suggestion', "
            "'question', 'completed_action', or 'uncertain_statement'"
        ),
    )
    category: str = Field(
        ...,
        description="Category: 'commitment', 'decision', 'blocker', or 'progress'",
    )
    certainty: str = Field(
        ...,
        description="Certainty rating: 'confirmed_fact', 'inferred', or 'unknown'",
    )
    source_quote: str = Field(
        ...,
        description=(
            "Verbatim excerpt from transcript supporting statement. Must be exact substring."
        ),
    )
    source_speaker: str | None = Field(
        None,
        description="Speaker name if explicitly identifiable in transcript; otherwise null.",
    )
    owner: str | None = Field(
        None,
        description="Explicitly named individual responsible if stated; otherwise null.",
    )
    deadline: str | None = Field(
        None,
        description="Explicit date or time deadline if stated in transcript; otherwise null.",
    )
    confidence: float | None = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Defensible confidence between 0.0 and 1.0 based on text. Null if uncertain.",
    )
    evidence_explanation: str | None = Field(
        None,
        description="Evidence-based explanation linking this item directly to source text.",
    )
    suggested_action: str | None = Field(
        None,
        description="Recommended operational next step if applicable; otherwise null.",
    )


class GeminiExtractionResponse(BaseModel):
    signals: list[GeminiCandidateSignal] = Field(
        default_factory=list,
        description="List of extracted signals from the transcript.",
    )


class GnaniCandidateSignal(BaseModel):
    statement: str = Field(
        ...,
        description="Concise statement/title of the action, commitment, or decision",
    )
    item_type: Literal[
        "commitment",
        "decision",
        "suggestion",
        "question",
        "completed_action",
        "uncertain_statement",
    ] = Field(
        ...,
        description="Signal classification type.",
    )
    category: Literal["commitment", "decision", "blocker", "progress"] = Field(
        ...,
        description="Signal category.",
    )
    certainty: Literal["confirmed_fact", "inferred", "unknown"] = Field(
        ...,
        description="Certainty rating.",
    )
    source_quote: str = Field(
        ...,
        description=(
            "Verbatim excerpt from transcript supporting statement. Must be exact substring."
        ),
    )
    source_speaker: str | None = Field(
        None,
        description="Speaker name if explicitly identifiable in transcript; otherwise null.",
    )
    owner: str | None = Field(
        None,
        description="Explicitly named individual responsible if stated; otherwise null.",
    )
    deadline: str | None = Field(
        None,
        description="Explicit date or time deadline if stated in transcript; otherwise null.",
    )
    confidence: float | None = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Defensible confidence between 0.0 and 1.0 based on text. Null if uncertain.",
    )
    evidence_explanation: str | None = Field(
        None,
        description="Evidence-based explanation linking this item directly to source text.",
    )
    suggested_action: str | None = Field(
        None,
        description="Recommended operational next step if applicable; otherwise null.",
    )


class GnaniExtractionResponse(BaseModel):
    signals: list[GnaniCandidateSignal] = Field(
        default_factory=list,
        description="List of extracted signals from the transcript.",
    )


def build_extraction_prompt(transcript_text: str, context: dict[str, Any] | None = None) -> str:
    """Build the standardized evidence-backed signal extraction prompt."""
    ctx_title = (context or {}).get("title", "Business Conversation")
    return (
        "You are the structured extraction engine of FounderSignal, an AI operating "
        "companion for founders.\n"
        "Extract commitments, decisions, and factual statements from the following "
        "conversation transcript.\n\n"
        f"CONVERSATION CONTEXT:\nTitle: {ctx_title}\n\n"
        "STRICT EXTRACTION RULES:\n"
        "1. EVIDENCE OVER ASSUMPTIONS: Every item must have an exact, verbatim 'source_quote' "
        "from the transcript.\n"
        "2. NO HALLUCINATIONS: Never invent owners, deadlines, monetary figures, or actions.\n"
        "   - When a named speaker commits using first person ('I will ...'), set 'owner' to "
        "that speaker's name; if no specific owner is explicitly stated, set 'owner' to null.\n"
        "   - When a specific date, day, or time deadline is explicitly stated (e.g., "
        "'Thursday at 5 PM'), extract it into 'deadline'; otherwise set 'deadline' to null.\n"
        "   - If the speaker is not identifiable from the text, set 'source_speaker' "
        "to null.\n"
        "3. PRECISE CLASSIFICATION:\n"
        "   - 'item_type' must be one of: 'commitment', 'decision', 'suggestion', "
        "'question', 'completed_action', 'uncertain_statement'.\n"
        "   - 'category' must be one of: 'commitment', 'decision', 'blocker', 'progress'.\n"
        "   - 'certainty' must be one of: 'confirmed_fact', 'inferred', 'unknown'.\n"
        "   - Do NOT classify questions, suggestions, or past completed actions as "
        "'commitment'.\n"
        "   - Only classify an item as 'commitment' if a participant explicitly agrees or "
        "promises to perform future work.\n"
        "4. CONFIDENCE SCORE:\n"
        "   - Provide 'confidence' between 0.0 and 1.0 based solely on how clearly and "
        "unambiguously the text states the commitment.\n"
        "   - If ambiguous, hypothetical, or vague, set confidence to null or a low value.\n"
        "5. EXPLANATION:\n"
        "   - Provide an 'evidence_explanation' detailing why the source quote justifies "
        "this extraction.\n\n"
        f'TRANSCRIPT TO ANALYZE:\n"""\n{transcript_text}\n"""\n'
    )


def _strip_markdown_fences(raw_text: str) -> str:
    """Strip optional ```json ... ``` fences from an LLM response."""
    clean_text = raw_text.strip()
    if clean_text.startswith("```"):
        lines = clean_text.splitlines()
        if len(lines) == 1:
            # Single-line fenced block e.g. ```json {"signals": []}```
            inner = clean_text[3:]
            if inner.endswith("```"):
                inner = inner[:-3]
            first_space = inner.find(" ")
            first_brace = inner.find("{")
            if first_space != -1 and (first_brace == -1 or first_space < first_brace):
                inner = inner[first_space + 1 :]
            return inner.strip()
        lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        clean_text = "\n".join(lines).strip()
    return clean_text


def _filter_verbatim_signals(
    candidates: Sequence[GeminiCandidateSignal | GnaniCandidateSignal],
    transcript_text: str,
) -> list[ExtractedSignal]:
    """Keep only signals whose source_quote appears verbatim in transcript_text."""
    signals: list[ExtractedSignal] = []
    for cand in candidates:
        quote_cand = cand.source_quote.strip()
        if quote_cand.startswith(('"', "'", "“")) and quote_cand.endswith(('"', "'", "”")):
            quote_cand = quote_cand[1:-1].strip()

        if not quote_cand or quote_cand not in transcript_text:
            continue

        signals.append(
            ExtractedSignal(
                category=cand.category,
                statement=cand.statement,
                certainty=cand.certainty,
                confidence=cand.confidence,
                source_quote=quote_cand,
                source_speaker=cand.source_speaker,
                suggested_action=cand.suggested_action,
                owner=cand.owner,
                deadline=cand.deadline,
                evidence_explanation=cand.evidence_explanation,
                item_type=cand.item_type,
            )
        )
    return signals


class ExtractionResult(BaseModel):
    provider: str
    is_mock: bool
    model_name: str
    signals: list[ExtractedSignal]
    metadata: dict[str, Any] = Field(default_factory=dict)


class LLMProvider(BaseProvider):
    """Abstract interface for LLM extraction and synthesis."""

    @abstractmethod
    async def extract_signals(
        self,
        transcript_text: str,
        context: dict[str, Any] | None = None,
    ) -> ExtractionResult:
        """Extract decisions, commitments, and facts with source quotes and confidence."""
        pass


class MockLLMProvider(LLMProvider):
    """Mock LLM Provider for local testing and deterministic validation."""

    @property
    def provider_name(self) -> str:
        return "mock_llm"

    @property
    def is_mock(self) -> bool:
        return True

    async def extract_signals(
        self,
        transcript_text: str,
        context: dict[str, Any] | None = None,
    ) -> ExtractionResult:
        if not transcript_text or not transcript_text.strip():
            return ExtractionResult(
                provider=self.provider_name,
                is_mock=True,
                model_name="mock-extractor-v1",
                signals=[],
                metadata={"processed_chars": 0},
            )

        return ExtractionResult(
            provider=self.provider_name,
            is_mock=True,
            model_name="mock-extractor-v1",
            signals=[
                ExtractedSignal(
                    category="commitment",
                    statement="Prepare onboarding flow before Thursday client review.",
                    certainty="inferred",
                    confidence=0.92,
                    source_quote=(
                        "Let's ensure the onboarding flow is ready by Thursday "
                        "before client review."
                    ),
                    source_speaker="Founder",
                    suggested_action="Confirm commitment and assign owner.",
                    owner=None,
                    deadline="Thursday",
                    evidence_explanation=(
                        "Founder explicitly proposed preparing onboarding flow "
                        "before Thursday review."
                    ),
                    item_type="commitment",
                )
            ],
            metadata={"processed_chars": len(transcript_text)},
        )


class GeminiLLMProvider(LLMProvider):
    """Google Gemini LLM Provider for structured commitment extraction using google-genai SDK."""

    def __init__(
        self,
        api_key: str,
        model_name: str | None = None,
        max_retries: int = 3,
        base_retry_delay: float = 1.0,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ExternalProviderException(
                provider="gemini",
                message="API key for Gemini LLM provider is not configured.",
            )
        self._api_key = api_key.strip()
        self.model_name = (model_name or settings.GEMINI_MODEL or "gemini-3.8-flash").strip()
        self.max_retries = max_retries
        self.base_retry_delay = base_retry_delay
        self._client: Any = None

    def __repr__(self) -> str:
        return f"<GeminiLLMProvider model='{self.model_name}'>"

    @property
    def provider_name(self) -> str:
        return "gemini"

    @property
    def is_mock(self) -> bool:
        return False

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                from google import genai

                self._client = genai.Client(api_key=self._api_key)
            except Exception as exc:
                raise ExternalProviderException(
                    provider="gemini",
                    message=f"Failed to initialize Google GenAI client: {exc}",
                ) from exc
        return self._client

    async def extract_signals(
        self,
        transcript_text: str,
        context: dict[str, Any] | None = None,
    ) -> ExtractionResult:
        if not transcript_text or not transcript_text.strip():
            return ExtractionResult(
                provider=self.provider_name,
                is_mock=False,
                model_name=self.model_name,
                signals=[],
                metadata={"processed_chars": 0},
            )

        client = self._get_client()
        from google.genai import errors, types

        prompt = build_extraction_prompt(transcript_text, context)

        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=GeminiExtractionResponse,
            temperature=0.1,
        )

        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                response = await client.aio.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=config,
                )
                break
            except errors.APIError as exc:
                last_error = exc
                is_transient = exc.code in (429, 500, 502, 503, 504) or isinstance(
                    exc, errors.ServerError
                )
                if is_transient and attempt < self.max_retries:
                    await asyncio.sleep(self.base_retry_delay * (2 ** (attempt - 1)))
                    continue
                error_msg = getattr(exc, "message", None) or str(exc)
                raise ExternalProviderException(
                    provider="gemini",
                    message=f"Gemini API error ({exc.code}): {error_msg}",
                ) from exc
            except TimeoutError as exc:
                last_error = exc
                if attempt < self.max_retries:
                    await asyncio.sleep(self.base_retry_delay * (2 ** (attempt - 1)))
                    continue
                raise ExternalProviderException(
                    provider="gemini",
                    message="Gemini API request timed out.",
                ) from exc
            except Exception as exc:
                raise ExternalProviderException(
                    provider="gemini",
                    message=f"Unexpected error communicating with Gemini: {exc}",
                ) from exc
        else:
            raise ExternalProviderException(
                provider="gemini",
                message=(
                    f"Gemini API request failed after {self.max_retries} attempts: {last_error}"
                ),
            )

        raw_text = (response.text or "").strip()
        if not raw_text:
            return ExtractionResult(
                provider=self.provider_name,
                is_mock=False,
                model_name=self.model_name,
                signals=[],
                metadata={"processed_chars": len(transcript_text), "raw_response_empty": True},
            )

        clean_text = _strip_markdown_fences(raw_text)

        try:
            parsed = GeminiExtractionResponse.model_validate_json(clean_text)
        except Exception as exc:
            raise ExternalProviderException(
                provider="gemini",
                message=f"Failed to parse structured JSON response from Gemini: {exc}",
            ) from exc

        signals = _filter_verbatim_signals(parsed.signals, transcript_text)

        return ExtractionResult(
            provider=self.provider_name,
            is_mock=False,
            model_name=self.model_name,
            signals=signals,
            metadata={"processed_chars": len(transcript_text)},
        )


class GnaniLLMProvider(LLMProvider):
    """Gnani Evon LLM Provider via Vachana OpenAI-compatible Chat Completions API.

    Follows official specs from docs.gnani.ai:
    - Endpoint: POST https://api.vachana.ai/v1/chat/completions
    - Default Model: evon-v3.5
    - Auth: X-API-Key-ID (or Bearer token)
    - Structured Output: response_format={"type": "json_schema", ...}
    """

    DEFAULT_ENDPOINT = "https://api.vachana.ai/v1/chat/completions"
    DEFAULT_MODEL = "evon-v3.5"

    def __init__(
        self,
        api_key: str,
        endpoint: str | None = None,
        model_name: str | None = None,
        timeout: float = 45.0,
        max_retries: int = 3,
        base_retry_delay: float = 1.0,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ExternalProviderException(
                provider="gnani",
                message="API key for Gnani LLM provider is not configured.",
            )
        self._api_key = api_key.strip()
        self._endpoint = (
            (endpoint or "").strip()
            or settings.GNANI_LLM_ENDPOINT.strip()
            or self.DEFAULT_ENDPOINT
        )
        self.model_name = (
            (model_name or "").strip()
            or settings.GNANI_LLM_MODEL.strip()
            or self.DEFAULT_MODEL
        )
        self.timeout = timeout
        self.max_retries = max(1, max_retries)
        self.base_retry_delay = base_retry_delay

    def __repr__(self) -> str:
        return f"<GnaniLLMProvider model='{self.model_name}' endpoint='{self._endpoint}'>"

    @property
    def provider_name(self) -> str:
        return "gnani"

    @property
    def is_mock(self) -> bool:
        return False

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "X-API-Key-ID": self._api_key,
        }

    async def _post_chat_completions(self, payload: dict[str, Any]) -> httpx.Response:
        """Send chat completions request with retry and backoff on transient failures."""
        last_error: Exception | None = None
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for attempt in range(1, self.max_retries + 1):
                try:
                    response = await client.request(
                        method="POST",
                        url=self._endpoint,
                        headers=self._headers(),
                        json=payload,
                    )

                    if (
                        response.status_code in {429, 500, 502, 503, 504}
                        and attempt < self.max_retries
                    ):
                        backoff = self.base_retry_delay * (2 ** (attempt - 1))
                        logger.warning(
                            "Gnani LLM returned HTTP %s. Retrying in %.2fs (attempt %d/%d)",
                            response.status_code,
                            backoff,
                            attempt,
                            self.max_retries,
                        )
                        await asyncio.sleep(backoff)
                        continue

                    if response.status_code >= 400:
                        err_detail = self._extract_error_message(response)
                        raise ExternalProviderException(
                            provider="gnani",
                            message=(
                                f"Gnani LLM API error ({response.status_code}): {err_detail}"
                            ),
                        )

                    return response
                except ExternalProviderException:
                    raise
                except (httpx.TimeoutException, TimeoutError) as exc:
                    last_error = exc
                    if attempt < self.max_retries:
                        backoff = self.base_retry_delay * (2 ** (attempt - 1))
                        logger.warning(
                            "Gnani LLM request timed out (%s). Retrying in %.2fs (attempt %d/%d)",
                            type(exc).__name__,
                            backoff,
                            attempt,
                            self.max_retries,
                        )
                        await asyncio.sleep(backoff)
                        continue
                    raise ExternalProviderException(
                        provider="gnani",
                        message="Gnani LLM API request timed out.",
                    ) from exc
                except (httpx.ConnectError, httpx.ReadError, httpx.RemoteProtocolError) as exc:
                    last_error = exc
                    if attempt < self.max_retries:
                        backoff = self.base_retry_delay * (2 ** (attempt - 1))
                        logger.warning(
                            "Gnani LLM transport error (%s). Retrying in %.2fs (attempt %d/%d)",
                            type(exc).__name__,
                            backoff,
                            attempt,
                            self.max_retries,
                        )
                        await asyncio.sleep(backoff)
                        continue
                    raise ExternalProviderException(
                        provider="gnani",
                        message=f"Failed to connect to Gnani LLM API: {exc}",
                    ) from exc
                except Exception as exc:
                    raise ExternalProviderException(
                        provider="gnani",
                        message=f"Unexpected error communicating with Gnani LLM: {exc}",
                    ) from exc

        raise ExternalProviderException(
            provider="gnani",
            message=(
                f"Gnani LLM API request failed after {self.max_retries} attempts: {last_error}"
            ),
        )

    @staticmethod
    def _extract_error_message(response: httpx.Response) -> str:
        try:
            body = response.json()
            if isinstance(body, dict):
                err = body.get("error")
                if isinstance(err, dict) and err.get("message"):
                    return str(err["message"])[:300]
                if body.get("message"):
                    return str(body["message"])[:300]
                if body.get("detail"):
                    return str(body["detail"])[:300]
        except Exception:
            pass
        text = (response.text or "").strip()
        return text[:300] if text else (response.reason_phrase or "Request failed")[:300]

    async def extract_signals(
        self,
        transcript_text: str,
        context: dict[str, Any] | None = None,
    ) -> ExtractionResult:
        if not transcript_text or not transcript_text.strip():
            return ExtractionResult(
                provider=self.provider_name,
                is_mock=False,
                model_name=self.model_name,
                signals=[],
                metadata={"processed_chars": 0},
            )

        prompt = build_extraction_prompt(transcript_text, context)
        payload = {
            "model": self.model_name,
            "reasoning_effort": "none",
            "temperature": 0.1,
            "max_tokens": 2048,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "extraction_response",
                    "schema": GnaniExtractionResponse.model_json_schema(),
                },
            },
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a precise structured extraction engine. Return only valid JSON "
                        "matching the provided schema. Every source_quote must be an exact "
                        "verbatim substring of the transcript."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
        }

        response = await self._post_chat_completions(payload)

        try:
            body = response.json()
        except Exception as exc:
            raise ExternalProviderException(
                provider="gnani",
                message=f"Failed to decode JSON response from Gnani LLM: {exc}",
            ) from exc

        choices = body.get("choices") if isinstance(body, dict) else None
        if not isinstance(choices, list) or not choices:
            raise ExternalProviderException(
                provider="gnani",
                message="Gnani LLM response missing 'choices' array.",
            )

        first_choice = choices[0] if isinstance(choices[0], dict) else {}
        message = first_choice.get("message")
        if not isinstance(message, dict):
            raise ExternalProviderException(
                provider="gnani",
                message="Gnani LLM response choice missing 'message' object.",
            )
        raw_content = message.get("content")
        if raw_content is None:
            raw_text = ""
        elif isinstance(raw_content, str):
            raw_text = raw_content.strip()
        else:
            raise ExternalProviderException(
                provider="gnani",
                message="Gnani LLM response 'message.content' must be a string.",
            )
        if not raw_text:
            return ExtractionResult(
                provider=self.provider_name,
                is_mock=False,
                model_name=self.model_name,
                signals=[],
                metadata={"processed_chars": len(transcript_text), "raw_response_empty": True},
            )

        clean_text = _strip_markdown_fences(raw_text)
        try:
            parsed = GnaniExtractionResponse.model_validate_json(clean_text)
        except Exception as exc:
            finish_reason = first_choice.get("finish_reason")
            suffix = " (response truncated at max_tokens)" if finish_reason == "length" else ""
            raise ExternalProviderException(
                provider="gnani",
                message=f"Failed to parse structured JSON response from Gnani LLM{suffix}: {exc}",
            ) from exc

        signals = _filter_verbatim_signals(parsed.signals, transcript_text)
        metadata: dict[str, Any] = {"processed_chars": len(transcript_text)}
        if isinstance(body, dict) and isinstance(body.get("usage"), dict):
            metadata["usage"] = body["usage"]

        return ExtractionResult(
            provider=self.provider_name,
            is_mock=False,
            model_name=str(body.get("model") or self.model_name)
            if isinstance(body, dict)
            else self.model_name,
            signals=signals,
            metadata=metadata,
        )


def get_llm_provider() -> LLMProvider:
    """Factory for selecting LLM provider based on configuration."""
    provider_name = (settings.LLM_PROVIDER or "").strip().lower()
    if settings.is_production and (settings.MOCK_PROVIDERS or provider_name == "mock"):
        raise RuntimeError("Mock LLM provider cannot be used in production mode.")

    if settings.MOCK_PROVIDERS or provider_name == "mock":
        return MockLLMProvider()

    if provider_name in ("gnani", "gnani_evon"):
        api_key = (
            (settings.GNANI_LLM_API_KEY or "").strip()
            or (settings.GNANI_PRISMA_API_KEY or "").strip()
            or (settings.LLM_API_KEY or "").strip()
        )
        if not api_key:
            raise ExternalProviderException(
                provider="gnani",
                message="API key for LLM provider 'gnani' is not configured.",
            )
        return GnaniLLMProvider(
            api_key=api_key,
            endpoint=settings.GNANI_LLM_ENDPOINT,
            model_name=settings.GNANI_LLM_MODEL,
        )

    if provider_name == "gemini":
        api_key = (settings.GEMINI_API_KEY or "").strip() or (settings.LLM_API_KEY or "").strip()
        if not api_key:
            raise ExternalProviderException(
                provider="gemini",
                message="API key for LLM provider 'gemini' is not configured.",
            )
        return GeminiLLMProvider(
            api_key=api_key,
            model_name=settings.GEMINI_MODEL,
        )

    if provider_name in ["openai", "anthropic"]:
        if not (settings.LLM_API_KEY or "").strip():
            raise ExternalProviderException(
                provider=provider_name,
                message=f"API key for LLM provider '{provider_name}' is not configured.",
            )
        raise NotImplementedError(
            f"Production adapter for LLM provider '{provider_name}' requires live API credentials."
        )

    raise ExternalProviderException(
        provider="llm",
        message=f"Unsupported LLM provider '{settings.LLM_PROVIDER}'.",
    )
