"""Locate the calculator configuration and packaged data."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml


def resource_root() -> Path:
    """Read packaged calculator assets independently of the working directory."""
    packaged = Path(__file__).resolve().parent / "_assets"
    if packaged.is_dir():
        return packaged
    return Path(__file__).resolve().parents[2]


def project_root() -> Path:
    """Resolve repository root cleanly whether installed editable or run from source."""
    here = Path(__file__).resolve()
    for parent in [here.parent.parent.parent, Path.cwd()]:
        if (parent / "configs").is_dir():
            return parent
    return Path.cwd()


@lru_cache(maxsize=16)
def load_yaml_config(name: str) -> dict[str, Any]:
    path = resource_root() / "configs" / name
    if not path.exists() and name != "weapons.yaml":
        path = project_root() / "configs" / name
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)
