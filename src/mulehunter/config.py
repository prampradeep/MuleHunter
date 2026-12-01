"""Loads config/config.yaml with ${VAR} / ${VAR:-default} environment substitution."""
from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-((?:[^{}]|\{[^{}]*\})*))?\}")


def _expand(value: str) -> str:
    # repeat so that nested defaults like ${A:-${B}} resolve
    for _ in range(3):
        new = _VAR.sub(lambda m: os.environ.get(m.group(1)) or (m.group(2) or ""), value)
        if new == value:
            break
        value = new
    return value


def _walk(node):
    if isinstance(node, dict):
        return {k: _walk(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_walk(v) for v in node]
    if isinstance(node, str):
        s = _expand(node)
        if s.lower() in ("true", "false"):
            return s.lower() == "true"
        if re.fullmatch(r"-?\d+", s) and node != s:
            return int(s)
        return s
    return node


@lru_cache(maxsize=1)
def load_config(path: str | None = None) -> dict:
    path = Path(path) if path else PROJECT_ROOT / "config" / "config.yaml"
    with open(path) as f:
        return _walk(yaml.safe_load(f))


def read_jwt(path: str | Path, what: str) -> str:
    """Reads a JWT file: raw token, or Cloudera AI's /tmp/jwt JSON {"access_token": ...}."""
    p = Path(path)
    if not p.exists():
        raise RuntimeError(f"No {what} token: no JWT file at {p}")
    raw = p.read_text().strip()
    try:
        return json.loads(raw)["access_token"]
    except (ValueError, KeyError, TypeError):
        return raw


def project_path(*parts) -> Path:
    return PROJECT_ROOT.joinpath(*parts)
