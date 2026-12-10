"""Contract-driven scenario generator for multi-dataset batch jobs.

The generator knows nothing about the program beyond its job contract and its
source literals. Two ideas make generated datasets meaningful together:

* **Domains.** Fields that hold the same kind of value in different datasets
  (an account id in the account file, the card cross-reference and the balance
  file) share one small pool of values per scenario. Lookups between files then
  hit; dropping a few records makes some of them miss.
* **Completeness per scenario.** Each dataset is built from the combinations of
  its domain pools and then thinned with a keep-rate drawn per scenario: most
  scenarios are complete (happy path), some have gaps (not-found / abend paths).

Everything else is filled from the field's PICTURE with a bias towards
boundaries (zero, one unit, the PICTURE maximum, half-cent values) and towards
literals that appear in the program's logic.

    generator:
      domains:
        account: [ACCTFILE.ACCT-ID, XREFFILE.XREF-ACCT-ID, TCATBALF.TRANCAT-ACCT-ID]
        group:   [ACCTFILE.ACCT-GROUP-ID, DISCGRP.DIS-ACCT-GROUP-ID]
      pool_size: [1, 4]           # values per domain per scenario
      complete_rate: 0.6         # share of scenarios where no record is dropped
      keep_rates: [1.0, 0.9, 0.6, 0.3]  # otherwise, per dataset
      max_records: 40             # per dataset
"""

from __future__ import annotations

import itertools
import random
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable

from cobol_parity.cobol_structure import Decision, load_decisions, outcome_counts, program_literals
from cobol_parity.contract import FieldSpec, PicKind
from cobol_parity.jobs import CobolJobRunner, DatasetSpec, JobContract, Scenario

_TEXT = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


@dataclass(frozen=True)
class FieldRef:
    dd_name: str
    field_name: str


class ScenarioGenerator:
    def __init__(self, contract: JobContract, seed: int = 0) -> None:
        self.contract = contract
        self.seed = seed
        cfg = contract.generator_config
        self.domains: dict[str, list[FieldRef]] = {}
        for name, refs in (cfg.get("domains") or {}).items():
            parsed = []
            for ref in refs:
                dd, _, fname = str(ref).partition(".")
                ds = contract.dataset(dd.upper())
                fname = fname.upper()
                if fname not in {f.name for f in ds.record.data_fields}:
                    raise ValueError(f"Domain {name}: {fname} is not a field of {ds.dd_name}")
                parsed.append(FieldRef(ds.dd_name, fname))
            self.domains[name] = parsed
        self.pool_size = tuple(cfg.get("pool_size", [1, 4]))
        self.complete_rate = float(cfg.get("complete_rate", 0.6))
        self.keep_rates = list(cfg.get("keep_rates", [1.0, 0.9, 0.6, 0.3]))
        self.max_records = int(cfg.get("max_records", 40))
        source = contract.source_path.read_text(encoding="latin-1")
        strings, numbers = program_literals(source)
        self.string_literals = sorted(strings)
        self.number_literals = sorted(Decimal(n) for n in numbers)
        self.domain_of: dict[FieldRef, str] = {ref: name for name, refs in self.domains.items() for ref in refs}

    # -- value generation -------------------------------------------------- #

    def _field(self, ds: DatasetSpec, name: str) -> FieldSpec:
        return next(f for f in ds.record.data_fields if f.name == name)

    def _number(self, rng: random.Random, f: FieldSpec, boundary_bias: float = 0.5) -> Decimal:
        unit = Decimal(1).scaleb(-f.frac_digits)
        top = Decimal(10) ** f.int_digits - unit
        candidates = [Decimal(0), unit, top, top - unit, Decimal(1)]
        if f.frac_digits >= 2:
            candidates += [Decimal("0.05"), Decimal("0.5"), Decimal("0.99")]
        candidates += [n for n in self.number_literals if n <= top]
        if rng.random() < boundary_bias:
            value = rng.choice(candidates)
        else:
            digits = rng.randint(1, f.int_digits) if f.int_digits else 0
            whole = rng.randint(0, 10**digits - 1) if digits else 0
            frac = Decimal(rng.randint(0, 10**f.frac_digits - 1)).scaleb(-f.frac_digits) if f.frac_digits else 0
            value = Decimal(whole) + frac
        value = min(value, top)
        if f.signed and rng.random() < 0.3:
            value = -value
        return value.quantize(unit) if f.frac_digits else value.to_integral_value()

    def _text(self, rng: random.Random, f: FieldSpec) -> str:
        fitting = [s for s in self.string_literals if len(s) <= f.length]
        roll = rng.random()
        if fitting and roll < 0.3:
            return rng.choice(fitting)
        if roll < 0.45:
            return ""
        return "".join(rng.choice(_TEXT) for _ in range(rng.randint(1, f.length)))

    def _value(self, rng: random.Random, f: FieldSpec) -> Any:
        return self._text(rng, f) if f.kind == PicKind.ALPHANUMERIC else self._number(rng, f)

    def _pool(self, rng: random.Random, name: str) -> list[Any]:
        refs = self.domains[name]
        first = refs[0]
        f = self._field(self.contract.dataset(first.dd_name), first.field_name)
        # The narrowest field decides what fits in every dataset of the domain.
        for ref in refs[1:]:
            g = self._field(self.contract.dataset(ref.dd_name), ref.field_name)
            if g.length < f.length or (g.is_numeric and g.int_digits < f.int_digits):
                f = g
        size = rng.randint(*self.pool_size)
        pool: list[Any] = []
        attempts = 0
        while len(pool) < size and attempts < size * 20:
            attempts += 1
            value = self._text(rng, f) if f.kind == PicKind.ALPHANUMERIC else self._number(rng, f, 0.3)
            if f.is_numeric and value < 0 and not all(
                self._field(self.contract.dataset(r.dd_name), r.field_name).signed for r in refs
            ):
                value = -value
            if value not in pool:
                pool.append(value)
        return pool

    # -- scenarios --------------------------------------------------------- #

    def scenario(self, index: int) -> Scenario:
        rng = random.Random(self.seed * 1_000_003 + index)
        pools = {name: self._pool(rng, name) for name in self.domains}
        complete = rng.random() < self.complete_rate
        scenario: Scenario = {}
        for ds in self.contract.datasets:
            if not ds.is_input:
                continue
            fields = ds.record.data_fields
            domain_fields = [f.name for f in fields if FieldRef(ds.dd_name, f.name) in self.domain_of]
            combos: list[tuple[Any, ...]]
            if domain_fields:
                choices = [pools[self.domain_of[FieldRef(ds.dd_name, n)]] for n in domain_fields]
                combos = list(itertools.product(*choices))
                rng.shuffle(combos)
            else:
                combos = [() for _ in range(rng.randint(0, self.max_records))]
            keep = 1.0 if complete else rng.choice(self.keep_rates)
            rows = []
            for combo in combos[: self.max_records]:
                if rng.random() > keep:
                    continue
                row = {f.name: self._value(rng, f) for f in fields}
                row.update(dict(zip(domain_fields, combo)))
                rows.append(row)
            scenario[ds.dd_name] = _dedupe_keys(ds, rows, self.contract.sign_encoding)
        return scenario

    def scenarios(self, count: int, start: int = 0) -> list[Scenario]:
        return [self.scenario(i) for i in range(start, start + count)]


def _dedupe_keys(ds: DatasetSpec, rows: list[dict[str, Any]], sign_encoding: str) -> list[dict[str, Any]]:
    """Drop rows that would violate a unique (primary or alternate) key."""
    if not ds.keys:
        return rows
    from cobol_parity.codec import encode_native_record

    seen: list[set[bytes]] = [set() for _ in ds.keys]
    out = []
    for row in rows:
        rec = encode_native_record(ds.record, row, sign_encoding=sign_encoding)
        parts = [rec[k.offset : k.offset + k.length] for k in ds.keys]
        if any(not k.duplicates and p in s for k, p, s in zip(ds.keys, parts, seen)):
            continue
        for p, s in zip(parts, seen):
            s.add(p)
        out.append(row)
    return out


# --------------------------------------------------------------------------- #
# Coverage-guided generation
# --------------------------------------------------------------------------- #


@dataclass
class GuidedResult:
    corpus: list[Scenario]  # scenarios that each added at least one new outcome
    generated: int
    covered: set[tuple[int, str]]
    reachable: set[tuple[int, str]]
    history: list[tuple[int, int]]  # (scenarios generated, outcomes covered)

    @property
    def uncovered(self) -> set[tuple[int, str]]:
        return self.reachable - self.covered


def _outcomes_taken(decisions: list[Decision], hits: dict[int, int]) -> set[tuple[int, str]]:
    taken = set()
    for d in decisions:
        for label, count in outcome_counts(d, hits):
            if count:
                taken.add((d.line, label))
    return taken


def guided_generation(
    contract: JobContract,
    generate: Callable[[int], Scenario],
    budget: int = 500,
    patience: int = 150,
    reachable: set[tuple[int, str]] | None = None,
) -> GuidedResult:
    """Generate scenarios until every reachable outcome is covered, the budget is spent,
    or `patience` scenarios in a row add nothing. Keeps a minimal covering corpus."""
    from cobol_parity.job_coverage import parse_exclusions

    decisions = load_decisions(contract.source_path)
    if reachable is None:
        exclusions = parse_exclusions(contract.coverage_config)
        reachable = {
            (d.line, o.label)
            for d in decisions
            for o in d.outcomes
            if not any(e.matches(d, o.label) for e in exclusions)
        }
    covered: set[tuple[int, str]] = set()
    corpus: list[Scenario] = []
    history: list[tuple[int, int]] = []
    since_gain = 0
    generated = 0
    with CobolJobRunner(contract, coverage=True) as runner:
        while generated < budget and since_gain < patience and not reachable <= covered:
            scenario = generate(generated)
            generated += 1
            runner.run(scenario)
            new = (_outcomes_taken(decisions, runner.last_run_hits) & reachable) - covered
            if new:
                covered |= new
                corpus.append(scenario)
                since_gain = 0
                history.append((generated, len(covered)))
            else:
                since_gain += 1
    return GuidedResult(corpus, generated, covered, reachable, history)
