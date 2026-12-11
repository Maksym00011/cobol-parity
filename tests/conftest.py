"""Pytest configuration for cobol-parity test suite."""

from __future__ import annotations

import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "live: tests that call a live external LLM API using ANTHROPIC_API_KEY",
    )
