"""Abstract execution runner interface for legacy and candidate programs."""

from __future__ import annotations

import os
import subprocess
from abc import ABC, abstractmethod
from typing import Any

from cobol_parity.contract import ModuleContract

#: Upper bound for one program execution; override with PARITY_RUN_TIMEOUT (seconds).
DEFAULT_RUN_TIMEOUT = float(os.environ.get("PARITY_RUN_TIMEOUT", "120"))


class RunnerError(RuntimeError):
    """Raised when compiling or executing a legacy or candidate program fails."""


def run_program(cmd: list[str], timeout: float | None = None, **kwargs: Any) -> subprocess.CompletedProcess:
    """subprocess.run with a hard timeout, so a hanging translation cannot stall verification."""
    limit = DEFAULT_RUN_TIMEOUT if timeout is None else timeout
    try:
        return subprocess.run(cmd, timeout=limit, **kwargs)
    except subprocess.TimeoutExpired as exc:
        raise RunnerError(f"Program did not finish within {limit:.0f}s: {cmd[0]}") from exc


class Runner(ABC):
    """Executes a batch of contract inputs against one implementation."""

    @abstractmethod
    def run_batch(
        self,
        contract: ModuleContract,
        inputs: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Run all input cases in isolation and return decoded output records."""

    def run_files(
        self,
        contract: ModuleContract,
        input_datasets: dict[str, list[dict[str, Any]]],
    ) -> dict[str, list[dict[str, Any]]]:
        """Run a multi-file FILE_IO batch and return decoded outputs keyed by DD name."""
        raise NotImplementedError(f"{self.__class__.__name__} does not implement run_files")

    def close(self) -> None:
        """Release any cached build directories."""
