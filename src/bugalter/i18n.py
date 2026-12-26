from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

LOCALES = ("ru", "uz", "uz-Cyrl")
DEFAULT_LOCALE = "ru"
DIR = Path(__file__).parent / "locales"


def reload_locales() -> None:
    _bundle.cache_clear()


@lru_cache
def _bundle(locale: str) -> dict[str, str]:
    path = DIR / f"{locale}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def t(locale: str, key: str, **kwargs: object) -> str:
    loc = locale if locale in LOCALES else DEFAULT_LOCALE
    text = _bundle(loc).get(key) or _bundle(DEFAULT_LOCALE).get(key) or key
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return text
    return text


def account_name(account, locale: str) -> str:
    if locale == "uz":
        return account.name_uz
    if locale == "uz-Cyrl":
        return account.name_uz_cyrl
    return account.name_ru


def org_name(org, locale: str) -> str:
    if locale == "uz":
        return org.name_uz
    if locale == "uz-Cyrl":
        return org.name_uz_cyrl
    return org.name_ru


def item_name(item, locale: str) -> str:
    if locale == "uz":
        return item.name_uz
    if locale == "uz-Cyrl":
        return item.name_uz_cyrl
    return item.name_ru
