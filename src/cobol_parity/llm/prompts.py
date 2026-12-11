"""Prompt templates and Java code extraction for self-healing translation."""

from __future__ import annotations

import re

from cobol_parity.contract import ModuleContract
from cobol_parity.gotchas import GotchaRule
from cobol_parity.llm.client import LLMMessage
from cobol_parity.report import VerificationReport
from cobol_parity.shrinker import ShrunkCounterexample

_JAVA_FENCE_RE = re.compile(r"```(?:java)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_TRUNC_MARKER = "... [truncated]"


def _truncate(text: str, max_chars: int) -> str:
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text
    if max_chars <= len(_TRUNC_MARKER):
        return text[:max_chars]
    return text[: max_chars - len(_TRUNC_MARKER)] + _TRUNC_MARKER


def extract_java_code(text: str) -> str:
    """Extract Java source code from markdown fences or raw text."""
    match = _JAVA_FENCE_RE.search(text)
    if match:
        return match.group(1).strip() + "\n"
    return text.strip() + "\n"


def _describe_record(title: str, fields_desc: list[str]) -> str:
    return f"{title}:\n" + "\n".join(f"  - {line}" for line in fields_desc)


def build_initial_translation_prompt(
    contract: ModuleContract,
    cobol_source: str,
    copybook_source: str | None,
    gotchas: list[GotchaRule],
    class_name: str,
) -> list[LLMMessage]:
    """Build system + user messages requesting an exact semantic Java translation."""
    in_desc = _describe_record(
        f"Input record {contract.input_record.name}",
        [f"{f.name}: PIC {f.pic} ({f.kind.value})" for f in contract.input_record.data_fields],
    )
    out_desc = _describe_record(
        f"Output record {contract.output_record.name}",
        [f"{f.name}: PIC {f.pic} ({f.kind.value})" for f in contract.output_record.data_fields],
    )
    gotcha_block = "\n".join(
        f"- [{g.id}] {g.prompt_hint}" for g in gotchas
    ) or "- Use exact BigDecimal arithmetic."

    system = (
        "You are an expert COBOL-to-Java migration engineer. "
        "Your goal is 100% behavioral and arithmetic equivalence with IBM/GnuCOBOL, "
        "not approximate refactoring. Return only valid Java 21 source code."
    )

    copy_section = f"\nCopybook:\n```cobol\n{copybook_source}\n```\n" if copybook_source else ""
    user = f"""Translate the COBOL module `{contract.program_id}` into a public Java 21 class named `{class_name}` (no package declaration).

Required Java signature:
```java
public final class {class_name} {{
    public static Map<String, Object> execute(Map<String, Object> input) {{ ... }}
}}
```
- Numeric inputs in `input` are `java.math.BigDecimal`; alphanumeric inputs are `String` (padded to fixed width).
- Return a `Map<String, Object>` containing every output field with `BigDecimal` (exact scale) or `String`.

{in_desc}

{out_desc}

Critical COBOL Semantic Traps to preserve:
{gotcha_block}
{copy_section}
COBOL Source:
```cobol
{cobol_source}
```
"""
    return [LLMMessage(role="system", content=system), LLMMessage(role="user", content=user)]


def build_repair_prompt(
    previous_java: str,
    compile_error: str | None,
    report: VerificationReport | None,
    shrunk_examples: list[ShrunkCounterexample],
    max_examples: int = 5,
    max_example_chars: int = 400,
    max_error_chars: int = 2000,
    max_prompt_chars: int = 12000,
) -> list[LLMMessage]:
    """Build repair feedback containing truncated compile errors or minimal counterexamples."""
    system = (
        "You are fixing a Java translation of a COBOL module to achieve 100% differential parity. "
        "Return the complete corrected Java 21 source file in a ```java code block."
    )

    if compile_error:
        clipped_err = _truncate(compile_error, max_error_chars)
        body = f"""The previous Java code failed to compile or run:

```
{clipped_err}
```

Previous Java code:
```java
{previous_java}
```

Fix the compilation/runtime error and preserve exact COBOL semantics."""
    else:
        assert report is not None
        examples_text: list[str] = []
        if shrunk_examples:
            for idx, ex in enumerate(shrunk_examples[:max_examples], start=1):
                diffs_str = "; ".join(
                    f"{d.field_name}: COBOL={d.expected!r}, Java={d.actual!r}"
                    for d in ex.field_diffs
                )
                line = f"{idx}. Minimal input={ex.minimal_input} -> {diffs_str}"
                examples_text.append(_truncate(line, max_example_chars))
        else:
            for diff in report.diffs[:max_examples]:
                diffs_str = "; ".join(
                    f"{d.field_name}: COBOL={d.expected!r}, Java={d.actual!r}"
                    for d in diff.field_diffs
                )
                line = f"- Input={diff.input_data} -> {diffs_str}"
                examples_text.append(_truncate(line, max_example_chars))

        examples_block = _truncate(
            "\n".join(examples_text),
            max(max_example_chars, max_examples * max_example_chars),
        )
        body = f"""Differential verification failed ({report.matched_cases}/{report.total_cases} matched, {report.mismatched_cases} mismatched).

Minimal counterexamples where COBOL and your Java diverge:
{examples_block}

Previous Java code:
```java
{previous_java}
```

Identify the exact COBOL semantic difference (e.g., truncation vs HALF_UP, silent overflow, unsigned sign stripping, intermediate precision, EBCDIC collation) and return the full fixed Java class."""

    body = _truncate(body, max_prompt_chars)
    return [LLMMessage(role="system", content=system), LLMMessage(role="user", content=body)]
