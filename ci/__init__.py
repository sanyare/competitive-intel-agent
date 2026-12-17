"""Competitive intelligence agent: every fact is checked by code against its cited page."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class CIError(Exception):
    """An error whose message is safe to show the user."""


def save_text(path, text):
    """Write a text file atomically, creating parent folders."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def save_json(path, data):
    """Write JSON atomically."""
    save_text(path, json.dumps(data, ensure_ascii=False, indent=2))
