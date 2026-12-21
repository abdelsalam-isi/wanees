"""Screen grounding — OmniParser + SeeClick takes (slice 5, CC-BY-4.0 + Apache-2.0).

Sources (verified on disk, read-only):
- OmniParser (CC BY 4.0 — repo LICENSE is Creative Commons Attribution
  4.0 International): ``~/workspace/wanees-trials/projects/OmniParser-master``
  — GUI-grounding model: screenshot -> parsed UI elements (boxes +
  labels). Pointer verified: ``omnitool/`` + ``util/`` in the tree.
- SeeClick (Apache License 2.0): ``~/workspace/wanees-trials/projects/SeeClick-main``
  — GUI-grounding model: screenshot -> click point for an instruction.
  Pointer verified: ``agent_tasks/`` + ``synapse/`` in the tree.

Form of the take (MIT, with attribution): the GROUNDING ADAPTER —
``GroundingAdapter.parse(screenshot, instruction)`` returns elements
(``{x, y, w, h, label, confidence}``) and ``click_point`` for the phone
operator to act on. Staging reality: NO grounding model weights exist
in this environment (OmniParser/SeeClick are models, not just code),
so the live adapter FAILS CLOSED with a clear reason, and a
deterministic test detector (grid-based, labelled test-only) proves the
operator loop end to end without pretending a model ran. Live grounding
needs the model weights + a GPU/CPU inference step — recorded as owed
in the proof file. The adapter shape + the operator loop are the take.
"""
from __future__ import annotations

from pathlib import Path

BLOCKED_REASON = (
    "no GUI-grounding model weights in staging (OmniParser / SeeClick "
    "are models, not just code) — live grounding needs the weights + an "
    "inference step; nothing was downloaded.")


class GroundingAdapter:
    """Screenshot -> UI elements, OmniParser + SeeClick shape (rebuilt).

    ``model`` selects the grounding source (``omniparser`` parses all
    elements; ``seeclick`` predicts the click point for an instruction).
    With no weights both fail closed; ``test_detector=True`` enables the
    deterministic grid detector for the operator-loop proof only.
    """

    def __init__(self, model: str = "omniparser", test_detector: bool = False) -> None:
        if model not in ("omniparser", "seeclick"):
            raise ValueError(f"unknown grounding model: {model!r}")
        self.model = model
        self.test_detector = test_detector
        self.available = test_detector  # no weights in staging

    def status(self) -> dict:
        return {"model": self.model, "available": self.available,
                "blocked_reason": None if self.available else BLOCKED_REASON}

    def parse(self, screenshot: str | Path, instruction: str = "") -> dict:
        """Parse a screenshot into elements (+ click point for SeeClick)."""
        path = Path(screenshot)
        if not path.exists():
            return {"status": "error", "error": f"screenshot not found: {path}"}
        if not self.available:
            return {"status": "unavailable", "error": BLOCKED_REASON,
                    "model": self.model}
        # Test detector only: deterministic 3x3 grid, labelled as such.
        # It proves the operator loop (parse -> pick -> act); it is NOT a
        # model and its output must never be presented as one.
        elements = []
        for row in range(3):
            for col in range(3):
                elements.append({"x": col * 333, "y": row * 333, "w": 333,
                                 "h": 333,
                                 "label": f"test-cell r{row}c{col}",
                                 "confidence": 0.0})
        out: dict = {"status": "ok", "model": self.model,
                     "detector": "test-grid (NOT a model)",
                     "elements": elements}
        if self.model == "seeclick":
            # Click the centre cell for any instruction in test mode.
            out["click_point"] = {"x": 500, "y": 500}
            out["instruction"] = instruction
        return out
