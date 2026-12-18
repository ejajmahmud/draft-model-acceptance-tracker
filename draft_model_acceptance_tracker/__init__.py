"""Draft Model Acceptance Tracker: evaluates speculative decoding acceptance and adaptive gamma."""
from .core import (
    AcceptanceTracker,
    ClassAcceptanceStats,
    SpeculativeError,
    SpeculativeReport,
    SpeculativeStep,
    classify_token_text,
    expected_speculative_speedup,
    recommend_gamma,
)

__version__ = "0.1.0"
__all__ = [
    "AcceptanceTracker",
    "ClassAcceptanceStats",
    "SpeculativeError",
    "SpeculativeReport",
    "SpeculativeStep",
    "classify_token_text",
    "expected_speculative_speedup",
    "recommend_gamma",
]
