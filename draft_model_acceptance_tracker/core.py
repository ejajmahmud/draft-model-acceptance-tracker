"""Speculative decoding token-class acceptance histograms and adaptive gamma recommender."""
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


VALID_CLASSES = ("syntax_punctuation", "identifiers", "whitespace", "prose")
SYNTAX_RE = re.compile(r"^[\{\}\[\]\(\)\.,:;=<>\+\-\*/!&\|\^%~`\"'\\]+$")
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class SpeculativeError(ValueError):
    """Raised when speculative decoding step records or cost ratios are invalid."""


def classify_token_text(token: str) -> str:
    """Classify a leading draft token into syntax_punctuation, identifiers, whitespace, or prose."""
    if not token:
        return "prose"
    if token.isspace():
        return "whitespace"
    stripped = token.strip()
    if not stripped:
        return "whitespace"
    if SYNTAX_RE.match(stripped):
        return "syntax_punctuation"
    if "_" in stripped or (any(c.isupper() for c in stripped[1:]) and IDENT_RE.match(stripped)) or (any(c.isdigit() for c in stripped) and IDENT_RE.match(stripped)):
        return "identifiers"
    return "prose"


def expected_speculative_speedup(alpha: float, gamma: int, draft_to_target_cost_ratio: float) -> float:
    """
    Compute theoretical wall-clock speedup factor for speculative decoding:
    E[accepted + 1 bonus] / (gamma * c + 1), where E[tokens] = (1 - alpha^(gamma+1)) / (1 - alpha).
    """
    if not (0.0 <= alpha <= 1.0):
        raise SpeculativeError("alpha must be in [0.0, 1.0]")
    if gamma <= 0:
        raise SpeculativeError("gamma must be positive")
    if draft_to_target_cost_ratio <= 0.0:
        raise SpeculativeError("draft_to_target_cost_ratio must be positive")

    if alpha == 1.0:
        expected_tokens = float(gamma + 1)
    else:
        expected_tokens = (1.0 - (alpha ** (gamma + 1))) / (1.0 - alpha)
    step_cost = 1.0 + gamma * draft_to_target_cost_ratio
    return expected_tokens / step_cost


def recommend_gamma(
    alpha: float,
    draft_to_target_cost_ratio: float,
    min_gamma: int = 1,
    max_gamma: int = 12,
) -> Tuple[int, float]:
    """Return (optimal_gamma, peak_speedup) across candidate lookahead lengths."""
    if min_gamma <= 0 or max_gamma < min_gamma:
        raise SpeculativeError("Invalid gamma bounds")
    best_g = 1
    best_sp = 1.0
    for g in range(min_gamma, max_gamma + 1):
        sp = expected_speculative_speedup(alpha, g, draft_to_target_cost_ratio)
        if sp > best_sp + 1e-9:
            best_sp = sp
            best_g = g
    return best_g, best_sp


@dataclass(frozen=True)
class SpeculativeStep:
    """Observed speculative decoding step outcome."""

    token_class: str
    drafted: int
    accepted: int

    def __post_init__(self) -> None:
        if self.token_class not in VALID_CLASSES:
            raise SpeculativeError(f"Unknown token_class '{self.token_class}'")
        if self.drafted <= 0:
            raise SpeculativeError("drafted must be positive")
        if self.accepted < 0 or self.accepted > self.drafted:
            raise SpeculativeError("accepted must satisfy 0 <= accepted <= drafted")


@dataclass(frozen=True)
class ClassAcceptanceStats:
    """Aggregated acceptance metrics and recommended gamma for one token class."""

    token_class: str
    steps: int
    total_drafted: int
    total_accepted: int
    alpha: float
    mean_accepted_per_step: float
    recommended_gamma: int
    expected_speedup: float
    histogram: Dict[int, int]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "token_class": self.token_class,
            "steps": self.steps,
            "total_drafted": self.total_drafted,
            "total_accepted": self.total_accepted,
            "alpha": round(self.alpha, 4),
            "mean_accepted_per_step": round(self.mean_accepted_per_step, 3),
            "recommended_gamma": self.recommended_gamma,
            "expected_speedup": round(self.expected_speedup, 4),
            "histogram": {str(k): v for k, v in sorted(self.histogram.items())},
        }


@dataclass(frozen=True)
class SpeculativeReport:
    """Full speculative decoding acceptance report across all token classes."""

    total_steps: int
    overall_alpha: float
    recommended_global_gamma: int
    overall_expected_speedup: float
    draft_to_target_cost_ratio: float
    classes: Tuple[ClassAcceptanceStats, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_steps": self.total_steps,
            "overall_alpha": round(self.overall_alpha, 4),
            "recommended_global_gamma": self.recommended_global_gamma,
            "overall_expected_speedup": round(self.overall_expected_speedup, 4),
            "draft_to_target_cost_ratio": self.draft_to_target_cost_ratio,
            "classes": [c.to_dict() for c in self.classes],
        }


class AcceptanceTracker:
    """Tracks speculative decoding acceptance histograms per token class."""

    def __init__(self, draft_to_target_cost_ratio: float = 0.12, max_gamma: int = 12) -> None:
        if draft_to_target_cost_ratio <= 0.0:
            raise SpeculativeError("draft_to_target_cost_ratio must be positive")
        if max_gamma <= 0:
            raise SpeculativeError("max_gamma must be positive")
        self.draft_to_target_cost_ratio = draft_to_target_cost_ratio
        self.max_gamma = max_gamma
        self._steps: List[SpeculativeStep] = []

    def record(self, step: SpeculativeStep) -> None:
        self._steps.append(step)

    def summarize(self) -> SpeculativeReport:
        if not self._steps:
            raise SpeculativeError("No speculative steps recorded")

        grouped: Dict[str, List[SpeculativeStep]] = {}
        for st in self._steps:
            grouped.setdefault(st.token_class, []).append(st)

        class_stats: List[ClassAcceptanceStats] = []
        tot_drafted = 0
        tot_accepted = 0

        for cls in VALID_CLASSES:
            items = grouped.get(cls)
            if not items:
                continue
            d_sum = sum(x.drafted for x in items)
            a_sum = sum(x.accepted for x in items)
            tot_drafted += d_sum
            tot_accepted += a_sum
            alpha = a_sum / d_sum
            hist: Dict[int, int] = {}
            for x in items:
                hist[x.accepted] = hist.get(x.accepted, 0) + 1
            rec_g, sp = recommend_gamma(alpha, self.draft_to_target_cost_ratio, max_gamma=self.max_gamma)
            class_stats.append(
                ClassAcceptanceStats(
                    token_class=cls,
                    steps=len(items),
                    total_drafted=d_sum,
                    total_accepted=a_sum,
                    alpha=alpha,
                    mean_accepted_per_step=a_sum / len(items),
                    recommended_gamma=rec_g,
                    expected_speedup=sp,
                    histogram=hist,
                )
            )

        global_alpha = tot_accepted / tot_drafted
        global_g, global_sp = recommend_gamma(global_alpha, self.draft_to_target_cost_ratio, max_gamma=self.max_gamma)
        return SpeculativeReport(
            total_steps=len(self._steps),
            overall_alpha=global_alpha,
            recommended_global_gamma=global_g,
            overall_expected_speedup=global_sp,
            draft_to_target_cost_ratio=self.draft_to_target_cost_ratio,
            classes=tuple(class_stats),
        )


def analyze_steps_payload(payload: Mapping[str, Any]) -> SpeculativeReport:
    """Parse JSON {draft_to_target_cost_ratio?, steps} and return SpeculativeReport."""
    ratio = float(payload.get("draft_to_target_cost_ratio", 0.12))
    max_g = int(payload.get("max_gamma", 12))
    tracker = AcceptanceTracker(draft_to_target_cost_ratio=ratio, max_gamma=max_g)
    for item in payload["steps"]:
        t_cls = item.get("token_class") or classify_token_text(str(item.get("token", "")))
        tracker.record(SpeculativeStep(token_class=t_cls, drafted=int(item["drafted"]), accepted=int(item["accepted"])))
    return tracker.summarize()
