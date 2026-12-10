"""Abstract execution runner interface for legacy and candidate programs."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from cobol_parity.contract import ModuleContract


class RunnerError(RuntimeError):
    """Raised when compiling or executing a legacy or candidate program fails."""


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
