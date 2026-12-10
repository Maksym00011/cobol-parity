"""Differential verification engine for COBOL to Java migrations."""

from cobol_parity.certificate import ModuleCertificate, build_certificate
from cobol_parity.comparator import CaseDiff, FieldDiff, compare_outputs
from cobol_parity.contract import (
    CompareRule,
    ExecutionMode,
    FieldSpec,
    FileBinding,
    ModuleContract,
    PicKind,
    RecordSpec,
    SignMode,
    UsageKind,
    load_contract,
)
from cobol_parity.copybook import UnsupportedCobolFeatureError, parse_copybook, parse_pic
from cobol_parity.coverage import CobolCoverageReport, measure_cobol_coverage
from cobol_parity.engine import DifferentialEngine
from cobol_parity.generator import InputGenerator
from cobol_parity.gotchas import GOTCHA_CATALOG, GotchaRule, select_relevant_gotchas
from cobol_parity.mutation import (
    BigDecimalMutator,
    MutantResult,
    MutationReport,
    PitestIntegration,
    run_mutation_suite,
)
from cobol_parity.report import DiffCluster, VerificationReport
from cobol_parity.runner import Runner, RunnerError
from cobol_parity.shrinker import InputShrinker, ShrunkCounterexample
from cobol_parity.translator import (
    IterationLog,
    SelfHealingTranslator,
    TranslationResult,
    TranslationStatus,
)
from cobol_parity.waivers import WaivedDiff, WaiverRule, load_waivers

__all__ = [
    "BigDecimalMutator",
    "CaseDiff",
    "CobolCoverageReport",
    "CompareRule",
    "DiffCluster",
    "DifferentialEngine",
    "ExecutionMode",
    "FieldDiff",
    "FieldSpec",
    "FileBinding",
    "GOTCHA_CATALOG",
    "GotchaRule",
    "InputGenerator",
    "InputShrinker",
    "IterationLog",
    "ModuleCertificate",
    "ModuleContract",
    "MutantResult",
    "MutationReport",
    "PicKind",
    "PitestIntegration",
    "RecordSpec",
    "Runner",
    "RunnerError",
    "SelfHealingTranslator",
    "ShrunkCounterexample",
    "SignMode",
    "TranslationResult",
    "TranslationStatus",
    "UnsupportedCobolFeatureError",
    "UsageKind",
    "VerificationReport",
    "WaivedDiff",
    "WaiverRule",
    "build_certificate",
    "compare_outputs",
    "load_contract",
    "load_waivers",
    "measure_cobol_coverage",
    "parse_copybook",
    "parse_pic",
    "run_mutation_suite",
    "select_relevant_gotchas",
]
