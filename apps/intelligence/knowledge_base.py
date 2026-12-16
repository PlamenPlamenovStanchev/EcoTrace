"""Configuration boundary for a future Chroma-backed EPA knowledge base."""

from __future__ import annotations

from pathlib import Path


def configured_knowledge_base_path(path: Path) -> Path:
    """Return a configured path without creating or opening a Chroma database."""
    if not path.is_absolute():
        raise ValueError('knowledge-base path must be absolute.')
    return path
