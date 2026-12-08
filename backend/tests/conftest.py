"""Shared pytest fixtures.

``LLM_FAKE=1`` is set before anything imports :mod:`app.config`, so no test ever needs
Ollama running. Tests run against the *real* built index at ``data/index``; the session
fixture builds it once if it is missing, which on a cold embedding cache takes about a
minute and afterwards a few seconds.

``test_routing.py`` has the same arrangement for ``backend/models/routing.joblib``, and
that one is no longer cheap: P9x widened the search to 84 configurations per stage and
added cross-validation of each stage's shortlist, so training from scratch takes about
five and a half minutes rather than the minute it used to. The artifact is gitignored,
so a clean checkout pays it once.
"""

from __future__ import annotations

import os

# Must happen before app.config is imported anywhere: Settings reads the environment
# once and is then frozen and cached.
os.environ.setdefault("LLM_FAKE", "1")
# Startup warm-up is a demo convenience and would load MiniLM in a thread on
# every TestClient. Tests exercise it directly instead; see test_api.py.
os.environ.setdefault("WARM_UP", "0")

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from app.config import Settings, get_settings  # noqa: E402
from app.ingest import index_is_built, ingest  # noqa: E402
from app.vectorstore import INCIDENTS, MESSAGES, SOPS, VectorStore, open_store  # noqa: E402


@pytest.fixture(scope="session")
def settings() -> Settings:
    """The application settings singleton."""
    return get_settings()


@pytest.fixture(scope="session", autouse=True)
def built_index(settings: Settings) -> None:
    """Guard LLM_FAKE and make sure the three collections exist before any test runs."""
    assert settings.llm_fake, "tests must run with LLM_FAKE=1"
    if not index_is_built(settings):
        ingest(rebuild=True, settings=settings)
    assert index_is_built(settings), "index could not be built"


@pytest.fixture(scope="session")
def unified(settings: Settings) -> pd.DataFrame:
    """The 1,800-row unified incident frame."""
    return pd.read_csv(settings.unified_csv, encoding="utf-8-sig")


@pytest.fixture(scope="session")
def sop_steps(settings: Settings) -> pd.DataFrame:
    """The 540-row SOP step frame."""
    return pd.read_csv(settings.sop_steps_csv, encoding="utf-8-sig")


@pytest.fixture(scope="session")
def message_catalog(settings: Settings) -> pd.DataFrame:
    """The ``Message_Catalog`` sheet."""
    return pd.read_excel(settings.labeled_incidents_xlsx, sheet_name="Message_Catalog")


@pytest.fixture(scope="session")
def sop_catalog(settings: Settings) -> pd.DataFrame:
    """The ``SOP_Catalog`` sheet."""
    return pd.read_excel(settings.labeled_incidents_xlsx, sheet_name="SOP_Catalog")


@pytest.fixture(scope="session")
def incident_store() -> VectorStore:
    """The ``incidents`` collection."""
    return open_store(INCIDENTS)


@pytest.fixture(scope="session")
def sop_store() -> VectorStore:
    """The ``sops`` collection."""
    return open_store(SOPS)


@pytest.fixture(scope="session")
def message_store() -> VectorStore:
    """The ``messages`` collection."""
    return open_store(MESSAGES)
