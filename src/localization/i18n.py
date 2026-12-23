"""Internacionalização do Carbon Pulse (A13).

Carrega ``languages.json`` (pt, en, es, fr, de, it), traduz chaves com
fallback para PT-BR e detecta o idioma do sistema via ``locale`` ou
variáveis de ambiente. Somente biblioteca padrão.

Uso::

    from src.localization import i18n
    i18n.t("nav_dashboard", "en")        # "Dashboard"
    i18n.t("items_selected", count=3)    # idioma do sistema
"""

from __future__ import annotations

import json
import locale
import os
from pathlib import Path
from typing import Any

LANGUAGES_FILE = Path(__file__).resolve().parent / "languages.json"
SUPPORTED_LANGUAGES = ("pt", "en", "es", "fr", "de", "it")
FALLBACK_LANGUAGE = "pt"

# Nomes de idioma que o Windows/locale podem devolver por extenso.
_LANGUAGE_WORDS = {
    "portuguese": "pt",
    "english": "en",
    "spanish": "es",
    "french": "fr",
    "german": "de",
    "italian": "it",
}

_cache: dict[Path, dict[str, dict[str, str]]] = {}


def normalize_language(code: str | None) -> str | None:
    """Normaliza ``pt-BR``, ``en_US.UTF-8`` ou ``Portuguese_Brazil`` para ``pt``/``en``/...

    Devolve ``None`` quando o idioma não é suportado.
    """
    if not code:
        return None
    raw = str(code).strip().lower().replace("-", "_")
    if not raw:
        return None
    base = raw.split("_")[0].split(".")[0].split("@")[0]
    if base in SUPPORTED_LANGUAGES:
        return base
    for word, language in _LANGUAGE_WORDS.items():
        if raw.startswith(word):
            return language
    return None


def load_languages(path: str | os.PathLike[str] | None = None) -> dict[str, dict[str, str]]:
    """Carrega e cacheia as traduções de ``languages.json``."""
    file = Path(path).resolve() if path else LANGUAGES_FILE
    if file in _cache:
        return _cache[file]
    with file.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("languages.json deve conter um objeto de idiomas")
    languages: dict[str, dict[str, str]] = {}
    for lang, entries in data.items():
        if not isinstance(entries, dict):
            raise ValueError(f"O idioma '{lang}' deve ser um objeto de chaves")
        code = normalize_language(lang) or str(lang).lower()
        languages[code] = {str(key): str(value) for key, value in entries.items()}
    _cache[file] = languages
    return languages


def available_languages() -> list[str]:
    """Lista os idiomas disponíveis na ordem canônica (pt primeiro)."""
    languages = load_languages()
    ordered = [code for code in SUPPORTED_LANGUAGES if code in languages]
    ordered.extend(sorted(set(languages) - set(ordered)))
    return ordered


def _system_locale_candidates() -> list[str]:
    """Coleta candidatos de locale do ambiente e da stdlib."""
    candidates: list[str] = []
    for variable in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(variable)
        if value:
            candidates.extend(part for part in value.split(":") if part)
    try:
        current = locale.getlocale()[0]
    except (ValueError, TypeError):
        current = None
    if current:
        candidates.append(current)
    return candidates


def detect_system_language() -> str:
    """Detecta o idioma do sistema; sempre devolve um idioma suportado."""
    for candidate in _system_locale_candidates():
        code = normalize_language(candidate)
        if code:
            return code
    return FALLBACK_LANGUAGE


def translate(
    key: str,
    lang: str | None = None,
    default: str | None = None,
    **fmt: Any,
) -> str:
    """Traduz ``key`` para ``lang`` (ou idioma do sistema), com fallback PT-BR.

    Valores podem conter marcadores ``{nome}`` preenchidos por ``fmt``.
    Chave inexistente devolve ``default`` ou a própria chave.
    """
    languages = load_languages()
    code = (normalize_language(lang) if lang else detect_system_language()) or FALLBACK_LANGUAGE
    value = languages.get(code, {}).get(key)
    if value is None:
        value = languages.get(FALLBACK_LANGUAGE, {}).get(key)
    if value is None:
        return default if default is not None else key
    if fmt:
        try:
            value = value.format(**fmt)
        except (KeyError, IndexError, ValueError):
            pass
    return value


# Apelido curto usado pela interface.
t = translate


class Translator:
    """Tradutor com idioma fixo, útil para uma janela ou página."""

    def __init__(self, language: str | None = None) -> None:
        self._language = (
            normalize_language(language) if language else detect_system_language()
        ) or FALLBACK_LANGUAGE

    @property
    def language(self) -> str:
        """Idioma atual do tradutor."""
        return self._language

    def set_language(self, code: str) -> str:
        """Troca o idioma; devolve o código efetivamente aplicado."""
        self._language = normalize_language(code) or FALLBACK_LANGUAGE
        return self._language

    def t(self, key: str, **fmt: Any) -> str:
        """Traduz uma chave no idioma atual."""
        return translate(key, self._language, **fmt)
