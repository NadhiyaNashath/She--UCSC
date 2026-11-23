"""Owner D: locale loading and default-language fallback without request state."""

import json
import re

from app.core.config import get_settings


def load_locale(lang: str) -> dict[str, str]:
    """Read a flat locale dictionary; unknown languages return an empty mapping."""
    if re.fullmatch(r"[a-z]{2}", lang) is None:
        return {}
    path = get_settings().locales_dir / f"{lang}.json"
    if not path.is_file():
        return {}
    data: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in data.items()
    ):
        raise ValueError(f"Locale {lang} must contain string keys and values")
    return data


def t(key: str, lang: str | None = None) -> str:
    """Resolve a key, then configured default language, then the key itself.

    Callers supporting a country should pass its default_language when the user
    has no language preference. TODO_TRANSLATE placeholders remain visible.
    """
    default_language = get_settings().default_language
    locale = load_locale(lang if lang is not None else default_language)
    if key in locale:
        return locale[key]
    return load_locale(default_language).get(key, key)
