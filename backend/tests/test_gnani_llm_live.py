import os

import pytest

from app.core.config import settings
from app.providers.llm.base import GnaniLLMProvider

# Only run live API test when explicitly opted in via RUN_LIVE_TESTS=1 and key is configured
_GNANI_KEY = (
    settings.GNANI_LLM_API_KEY
    or os.environ.get("GNANI_LLM_API_KEY", "")
    or settings.GNANI_PRISMA_API_KEY
    or os.environ.get("GNANI_PRISMA_API_KEY", "")
).strip()
RUN_LIVE = os.environ.get("RUN_LIVE_TESTS") == "1"
HAS_LIVE_GNANI_KEY = bool(_GNANI_KEY and "your_" not in _GNANI_KEY)


@pytest.mark.live
@pytest.mark.skipif(
    not (RUN_LIVE and HAS_LIVE_GNANI_KEY),
    reason="Opt-in live test: set RUN_LIVE_TESTS=1 with a valid Gnani API key",
)
@pytest.mark.asyncio
async def test_live_gnani_evon_structured_commitment_extraction() -> None:
    """LIVE integration test against Gnani Evon v3.5 Chat Completions API.

    Uses a short, non-sensitive synthetic business transcript snippet.
    """
    transcript_snippet = (
        "Founder: Team, let's lock in our key deliverables for this sprint.\n"
        "Priya: I will finalize the marketing pitch deck by Thursday at 5 PM.\n"
        "Founder: Perfect. Does anyone have ideas for next quarter?\n"
        "Alex: Maybe we could explore expanding to Tokyo next year."
    )

    provider = GnaniLLMProvider(
        api_key=_GNANI_KEY,
        endpoint=settings.GNANI_LLM_ENDPOINT,
        model_name=settings.GNANI_LLM_MODEL,
        max_retries=2,
        base_retry_delay=1.0,
    )

    result = await provider.extract_signals(
        transcript_snippet,
        context={"title": "Sprint Planning Delivery Check"},
    )

    assert result.provider == "gnani"
    assert not result.is_mock
    assert len(result.signals) >= 1

    priya_commits = [
        s
        for s in result.signals
        if s.item_type == "commitment" and "pitch deck" in s.statement.lower()
    ]
    assert len(priya_commits) >= 1
    commit = priya_commits[0]

    assert (
        "priya" in (commit.owner or "").lower() or "priya" in (commit.source_speaker or "").lower()
    )
    assert "thursday" in (commit.deadline or "").lower()
    assert commit.source_quote in transcript_snippet

