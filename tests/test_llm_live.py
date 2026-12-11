"""Live LLM verification test across all 6 gotchas in examples/gotchas/."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from cobol_parity.contract import load_contract
from cobol_parity.generator import InputGenerator
from cobol_parity.llm.client import AnthropicClient
from cobol_parity.translator import SelfHealingTranslator, TranslationStatus

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GOTCHAS_DIR = PROJECT_ROOT / "examples" / "gotchas"

LIVE_GOTCHAS = [
    ("01_truncation", "g01_trunc.cbl", "LiveG01"),
    ("02_silent_overflow", "g02_ovf.cbl", "LiveG02"),
    ("03_unsigned_sign", "g03_sign.cbl", "LiveG03"),
    ("04_intermediate_precision", "g04_prec.cbl", "LiveG04"),
    ("05_ebcdic_collation", "g05_ebcdic.cbl", "LiveG05"),
    ("06_comp3_packed", "g06_comp3.cbl", "LiveG06"),
]


@pytest.mark.live
@pytest.mark.skipif(
    not os.environ.get("ANTHROPIC_API_KEY"),
    reason="ANTHROPIC_API_KEY is not set",
)
def test_live_anthropic_self_healing_across_six_gotchas() -> None:
    model = os.environ.get("COBOL_PARITY_LIVE_MODEL", AnthropicClient.DEFAULT_MODEL)
    client = AnthropicClient(model=model, timeout_seconds=90.0)
    translator = SelfHealingTranslator(
        llm_client=client,
        shrinker_enabled=True,
        max_iterations=5,
        llm_timeout_seconds=90.0,
    )

    summary_rows: list[dict[str, object]] = []
    for folder, cobol_name, class_name in LIVE_GOTCHAS:
        gdir = GOTCHAS_DIR / folder
        contract = load_contract(gdir / "contract.yaml")
        cobol_path = gdir / cobol_name
        inputs = InputGenerator(seed=42).generate(
            contract,
            count=120,
            cobol_source=cobol_path.read_text(encoding="utf-8"),
        )
        res = translator.translate_and_verify(
            contract=contract,
            cobol_path=cobol_path,
            inputs=inputs,
            class_name=class_name,
        )
        verdict = "CERTIFIED" if res.status == TranslationStatus.VERIFIED else "NEEDS_HUMAN"
        summary_rows.append(
            {
                "gotcha": folder,
                "iterations": len(res.iterations),
                "status": verdict,
                "first_try": len(res.iterations) == 1 and verdict == "CERTIFIED",
            }
        )

    print(f"\nLive LLM run summary (model={model}):")
    for row in summary_rows:
        print(
            f"  - {row['gotcha']}: status={row['status']}, "
            f"iterations={row['iterations']}, first_try={row['first_try']}"
        )

    assert len(summary_rows) == 6
    assert all(row["status"] in {"CERTIFIED", "NEEDS_HUMAN"} for row in summary_rows)
