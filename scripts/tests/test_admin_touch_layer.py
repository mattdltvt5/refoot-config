"""Web Admin phone / tablet touch layer (< 1024px).

On a touch screen every control is at least --tap-min (44px): text inputs,
field chips, the YouTube Open / play buttons, bare icon buttons (delete,
refresh, Go to), secondary buttons, the Pending / Approved / Completed pills,
summaries and the Countries status selects. Text inputs use --input-font (16px)
so iOS Safari doesn't zoom the page on focus; text tokens step up one size.
Desktop (>= 1024, the sidebar layout) keeps its sizes. Tokens only: no px in the
layer's rules.
"""
import re
from pathlib import Path

ADMIN = (Path(__file__).resolve().parents[2] / "admin.html").read_text(encoding="utf-8")


def _layer():
    start = ADMIN.index("/* ── Phone / tablet touch layer (< 1024px)")
    block = ADMIN[start:ADMIN.index("</style>", start)]
    assert "@media (max-width: 1023px) {" in block
    return block


def test_tokens():
    assert "--input-font: 16px;" in ADMIN
    assert "--touch-gap: var(--space-2);" in ADMIN
    layer = _layer()
    for t in ("--font-base: 16px;", "--font-small: 14px;", "--control-h: var(--tap-min);", "--chip-height: var(--tap-min);"):
        assert t in layer, t


def test_every_small_control_reaches_tap_min():
    layer = _layer()
    for sel in (".ch-input", ".pl-input", ".bcast-name-input", ".form-input", ".field-chip", ".yt-btn",
                ".bcast-del-btn", ".bcast-pl-del", ".cov-goto-btn", ".wf-refresh", ".cand-refresh",
                ".cand-skip-btn", ".debug-clear-btn", ".btn-cred-clear", ".cand-tab",
                "details > summary", ".ctry-status", ".cand-row-actions > *"):
        assert sel in layer, sel
    assert layer.count("min-height: var(--tap-min)") >= 7
    assert ".yt-btn { min-width: var(--tap-min); justify-content: center; }" in layer
    assert "font-size: var(--input-font);" in layer


def test_layer_uses_tokens_not_pixels():
    rules = re.sub(r"/\*.*?\*/", "", _layer(), flags=re.S)  # comments may say "44px"
    body = rules[rules.index(":root {"):]
    assert not re.search(r"\b\d+px\b", body.split("}", 1)[1]), "hard-coded px in the touch layer's rules"
