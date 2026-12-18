"""Unit tests for draft-model-acceptance-tracker."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from draft_model_acceptance_tracker import (
    AcceptanceTracker,
    SpeculativeError,
    SpeculativeStep,
    classify_token_text,
    expected_speculative_speedup,
    recommend_gamma,
)
from draft_model_acceptance_tracker.cli import main as cli_main


class TestDraftModelAcceptanceTracker(unittest.TestCase):
    def test_token_class_classification(self) -> None:
        self.assertEqual(classify_token_text("):"), "syntax_punctuation")
        self.assertEqual(classify_token_text("   \n"), "whitespace")
        self.assertEqual(classify_token_text("kv_block_id"), "identifiers")
        self.assertEqual(classify_token_text("However"), "prose")

    def test_speedup_and_adaptive_gamma_scale_with_alpha(self) -> None:
        low_g, low_sp = recommend_gamma(alpha=0.25, draft_to_target_cost_ratio=0.15)
        high_g, high_sp = recommend_gamma(alpha=0.90, draft_to_target_cost_ratio=0.15)
        self.assertGreater(high_g, low_g)
        self.assertGreater(high_sp, low_sp)
        self.assertGreater(expected_speculative_speedup(0.85, 5, 0.10), 2.0)

    def test_tracker_builds_per_class_histograms(self) -> None:
        tr = AcceptanceTracker(draft_to_target_cost_ratio=0.10)
        tr.record(SpeculativeStep("syntax_punctuation", drafted=5, accepted=5))
        tr.record(SpeculativeStep("syntax_punctuation", drafted=5, accepted=4))
        tr.record(SpeculativeStep("prose", drafted=5, accepted=1))
        rep = tr.summarize()
        self.assertEqual(rep.total_steps, 2 + 1)
        by_cls = {c.token_class: c for c in rep.classes}
        self.assertEqual(by_cls["syntax_punctuation"].histogram, {5: 1, 4: 1})
        self.assertGreater(by_cls["syntax_punctuation"].recommended_gamma, by_cls["prose"].recommended_gamma)

    def test_rejects_invalid_steps_and_empty_tracker(self) -> None:
        with self.assertRaises(SpeculativeError):
            SpeculativeStep("prose", drafted=4, accepted=5)
        with self.assertRaises(SpeculativeError):
            SpeculativeStep("unknown_cls", drafted=4, accepted=2)
        with self.assertRaises(SpeculativeError):
            AcceptanceTracker().summarize()

    def test_extreme_alpha_one_and_zero_speedup(self) -> None:
        sp_zero = expected_speculative_speedup(0.0, gamma=4, draft_to_target_cost_ratio=0.1)
        self.assertLess(sp_zero, 1.0)
        sp_one = expected_speculative_speedup(1.0, gamma=4, draft_to_target_cost_ratio=0.1)
        self.assertAlmostEqual(sp_one, 5.0 / 1.4, places=4)

    def test_cli_demo_and_input_file(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["--demo"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertTrue(parsed["demo"])
        self.assertGreater(parsed["report"]["overall_expected_speedup"], 1.0)

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "spec.json"
            p.write_text(
                json.dumps({"steps": [{"token": "()", "drafted": 4, "accepted": 4}]}),
                encoding="utf-8",
            )
            out = io.StringIO()
            with redirect_stdout(out):
                rc2 = cli_main(["--input", str(p)])
            self.assertEqual(rc2, 0)
            self.assertEqual(json.loads(out.getvalue())["overall_alpha"], 1.0)
