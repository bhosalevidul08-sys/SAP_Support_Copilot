"""Application settings: one frozen dataclass, built once, overridable by environment.

Every path is derived from the repository root so the app works unchanged on Windows
and macOS. Call :func:`get_settings` instead of constructing :class:`Settings`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

#: Repository root: backend/app/config.py -> backend/app -> backend -> repo root.
REPO_ROOT = Path(__file__).resolve().parents[2]

# Recurring-problem candidate settings (see the threshold sweep in PROGRESS.md).
PROBLEM_DISTANCE = 0.40
PROBLEM_MIN_SIZE = 4
PROBLEM_WEIGHTS = {"size": 0.40, "effort": 0.30, "coverage_gap": 0.20, "module_spread": 0.10}


def _env_str(name: str, default: str) -> str:
    """Read a string environment variable, ignoring blanks."""
    value = os.environ.get(name, "").strip()
    return value or default


def _env_bool(name: str, default: bool = False) -> bool:
    """Read a boolean environment variable. ``1/true/yes/on`` are true."""
    value = os.environ.get(name, "").strip().lower()
    if not value:
        return default
    return value in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    """Read an integer environment variable, falling back on anything unparseable."""
    value = os.environ.get(name, "").strip()
    try:
        return int(value)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    """Read a float environment variable, falling back on anything unparseable."""
    value = os.environ.get(name, "").strip()
    try:
        return float(value)
    except ValueError:
        return default


def _env_path(name: str, default: Path) -> Path:
    """Read a filesystem path environment variable."""
    value = os.environ.get(name, "").strip()
    return Path(value).expanduser().resolve() if value else default


@dataclass(frozen=True, slots=True)
class Settings:
    """Immutable configuration for the whole backend.

    Environment overrides: ``DATA_DIR``, ``EMBED_MODEL``, ``LLM_MODEL``,
    ``LLM_FALLBACK``, ``LLM_FAKE``, ``DEMO``, ``NUM_CTX``, ``TEMPERATURE``,
    ``NUM_PREDICT``, ``LLM_KEEP_ALIVE``, ``WARM_UP``, ``K_INCIDENTS``, ``K_SOPS``,
    ``CHAT_THRESHOLD``, ``GAP_THRESHOLD``, ``MESSAGE_FUZZY_THRESHOLD``,
    ``LINK_TITLE_WEIGHT``.
    """

    # --- paths ---
    repo_root: Path = REPO_ROOT
    data_dir: Path = field(default_factory=lambda: _env_path("DATA_DIR", REPO_ROOT / "data"))
    raw_dir: Path = field(init=False)
    index_dir: Path = field(init=False)
    db_path: Path = field(init=False)
    models_dir: Path = field(default_factory=lambda: REPO_ROOT / "backend" / "models")

    # --- models ---
    embed_model: str = field(
        default_factory=lambda: _env_str(
            "EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2"
        )
    )
    llm_model: str = field(default_factory=lambda: _env_str("LLM_MODEL", "qwen2.5:3b"))
    llm_fallback: str = field(default_factory=lambda: _env_str("LLM_FALLBACK", "llama3.2:3b"))

    # --- modes ---
    llm_fake: bool = field(default_factory=lambda: _env_bool("LLM_FAKE"))
    demo: bool = field(default_factory=lambda: _env_bool("DEMO"))
    #: Whether startup pre-loads the lazy singletons and sends one tiny generation, so
    #: the first answer of a demo does not pay the ~8 s model load plus the MiniLM and
    #: routing-artifact load. Defaults on in demo mode only: ``pytest`` and a plain
    #: ``uvicorn`` dev server stay lazy unless ``WARM_UP=1`` is set.
    warm_up: bool = field(
        default_factory=lambda: _env_bool("WARM_UP", _env_bool("DEMO"))
    )

    # --- LLM generation (sized for an 8 GB, CPU-only laptop) ---
    num_ctx: int = field(default_factory=lambda: _env_int("NUM_CTX", 4096))
    temperature: float = field(default_factory=lambda: _env_float("TEMPERATURE", 0.2))
    num_predict: int = field(default_factory=lambda: _env_int("NUM_PREDICT", 600))
    #: How long Ollama keeps the model resident. Reloading a 3B model costs ~8 s on
    #: this hardware, so it is worth holding on to between requests in a demo.
    llm_keep_alive: str = field(default_factory=lambda: _env_str("LLM_KEEP_ALIVE", "30m"))

    # --- retrieval ---
    k_incidents: int = field(default_factory=lambda: _env_int("K_INCIDENTS", 5))
    k_sops: int = field(default_factory=lambda: _env_int("K_SOPS", 3))

    # --- thresholds ---
    #: ``python -m eval.tune_chat`` on the 48 authored validation questions (39 in scope,
    #: 7 out of scope): midpoint of 0.342018 (highest out-of-scope) and 0.416635 (lowest
    #: in-scope). P6's 0.4205925 came from 12 questions and declined that lowest one.
    chat_threshold: float = field(default_factory=lambda: _env_float("CHAT_THRESHOLD", 0.3793265))
    gap_threshold: float = field(
        default_factory=lambda: _env_float("GAP_THRESHOLD", 0.4175223112106323)
    )
    message_fuzzy_threshold: float = field(
        default_factory=lambda: _env_float("MESSAGE_FUZZY_THRESHOLD", 0.60)
    )
    #: Weight of the SOP *title* against the SOP title-plus-steps text when a catalog
    #: message is linked to a SOP at ingest time. Chosen on the SYN train + validation
    #: tickets only; see ``eval_messages.py --sweep``.
    link_title_weight: float = field(
        default_factory=lambda: _env_float("LINK_TITLE_WEIGHT", 0.50)
    )

    def __post_init__(self) -> None:
        # Derived paths live under data_dir, so they must be set after it is resolved.
        # object.__setattr__ is the documented way to do this on a frozen dataclass.
        object.__setattr__(self, "raw_dir", self.data_dir / "raw")
        object.__setattr__(self, "index_dir", self.data_dir / "index")
        object.__setattr__(self, "db_path", self.data_dir / "app.db")

    # --- known data files ---
    @property
    def unified_csv(self) -> Path:
        """The 1,800-row merged incident file."""
        return self.data_dir / "unified_incidents_1800.csv"

    @property
    def chatbot_test_csv(self) -> Path:
        """The held-out 33-question chatbot test set. Read-only, never used for tuning."""
        return self.data_dir / "chatbot_test_set_33.csv"

    @property
    def chatbot_heldout_csv(self) -> Path:
        """The fresh held-out chatbot set (P9z), frozen before any measurement.

        Read-only and never used for tuning; ``chatbot_heldout_v2.freeze.json`` beside it
        records the SHA-256 the evaluator checks before scoring it.
        """
        return self.data_dir / "chatbot_heldout_v2.csv"

    @property
    def sop_steps_csv(self) -> Path:
        """The 540-row SOP step file (90 SOPs x 6 steps)."""
        return self.raw_dir / "SAP_SolMan_SOP_Steps_540.csv"

    @property
    def labeled_incidents_xlsx(self) -> Path:
        """Workbook holding the ``Message_Catalog`` and ``SOP_Catalog`` sheets."""
        return self.raw_dir / "SAP_SolMan_Labeled_Incidents_300.xlsx"

    @property
    def trn_xlsx(self) -> Path:
        """The 1,500-row TRN training workbook (sheet ``All Records``)."""
        return self.raw_dir / "SAP_Incident_and_CR_Training_Dataset.xlsx"

    @property
    def chroma_dir(self) -> Path:
        """Chroma persistent-client directory."""
        return self.index_dir / "chroma"

    @property
    def emb_cache_dir(self) -> Path:
        """On-disk embedding cache, one ``.npy`` per cleaned text."""
        return self.index_dir / "emb_cache"

    @property
    def manifest_path(self) -> Path:
        """Index build manifest written by ``app.ingest``."""
        return self.index_dir / "manifest.json"

    @property
    def gaps_path(self) -> Path:
        """Knowledge-gap report written by ``app.gaps``."""
        return self.index_dir / "gaps.json"

    @property
    def routing_model_path(self) -> Path:
        """Trained routing classifier."""
        return self.models_dir / "routing.joblib"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide :class:`Settings` singleton."""
    return Settings()
