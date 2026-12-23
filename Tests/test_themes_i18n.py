"""Testes do A13: temas, cores, idiomas e i18n.

Roda na raiz do projeto:
    uv run --no-project --python 3.13 python Tests\\test_themes_i18n.py

Valida:
- languages.json com 6 idiomas e exatamente o mesmo conjunto de chaves;
- 50+ cores nomeadas sincronizadas entre themes.css e themes.js;
- 13 temas únicos (Blood Carbon padrão);
- logo preservada (object-fit: contain + filtro de tinta);
- API pública do themes.js e funções do i18n.py.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS_FILE = ROOT / "ui" / "css" / "themes.css"
JS_FILE = ROOT / "ui" / "js" / "themes.js"
LANG_FILE = ROOT / "src" / "localization" / "languages.json"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.localization import i18n  # noqa: E402

LANGS = ["pt", "en", "es", "fr", "de", "it"]

REQUIRED_KEYS = {
    "app_name",
    "app_tagline",
    "nav_dashboard",
    "nav_optimizer",
    "nav_ram",
    "nav_storage",
    "nav_startup",
    "nav_processes",
    "nav_gaming",
    "nav_battery",
    "nav_network",
    "nav_diagnostics",
    "nav_drivers",
    "nav_rescue",
    "nav_profiles",
    "nav_history",
    "nav_settings",
    "btn_apply",
    "btn_undo",
    "btn_run",
    "btn_cancel",
    "btn_confirm",
    "btn_close",
    "btn_refresh",
    "btn_export",
    "btn_import",
    "search_ph",
    "admin_required",
    "risk_low",
    "risk_med",
    "risk_high",
    "status_applied",
    "status_not_applied",
    "status_unknown",
    "status_unavailable",
    "ultra_light",
    "theme",
    "language",
    "animation",
    "monitoring",
    "running",
    "done_ok",
    "failed",
    "need_admin",
    "na_disponivel",
}

THEME_IDS = [
    "blood-carbon",
    "pure-amoled",
    "midnight",
    "cyber-red",
    "neon-blue",
    "purple-galaxy",
    "matrix",
    "emerald",
    "arctic",
    "titanium",
    "cyberpunk",
    "gold",
    "christmas",
]

_failures: list[str] = []


def check(condition: bool, message: str) -> None:
    """Registra uma falha sem interromper os demais testes."""
    if not condition:
        _failures.append(message)


def between(text: str, start: str, end: str) -> str:
    """Recorta o trecho entre dois marcadores (exclusivos)."""
    begin = text.index(start) + len(start)
    finish = text.index(end, begin)
    return text[begin:finish]


def test_languages_json() -> tuple[int, int]:
    """Valida idiomas e chaves idênticas em todos eles."""
    data = json.loads(LANG_FILE.read_text(encoding="utf-8"))
    check(isinstance(data, dict), "languages.json deve ser um objeto")
    check(set(data) == set(LANGS), f"idiomas esperados {LANGS}, encontrados {sorted(data)}")

    key_sets = {lang: set(entries) for lang, entries in data.items()}
    reference = key_sets.get("pt", set())
    for lang in LANGS:
        check(lang in data, f"idioma ausente: {lang}")
        check(
            key_sets.get(lang) == reference,
            f"chaves diferentes em '{lang}': "
            f"faltam {sorted(reference - key_sets.get(lang, set()))}, "
            f"sobram {sorted(key_sets.get(lang, set()) - reference)}",
        )
        check(
            REQUIRED_KEYS <= key_sets.get(lang, set()),
            f"chaves mínimas ausentes em '{lang}': {sorted(REQUIRED_KEYS - key_sets.get(lang, set()))}",
        )
        for key, value in data.get(lang, {}).items():
            check(
                isinstance(value, str) and bool(value.strip()),
                f"valor vazio em {lang}.{key}",
            )
        check(
            data.get(lang, {}).get("app_name") == "Carbon Pulse",
            f"app_name não pode ser traduzido em '{lang}'",
        )
    return len(data), len(reference)


def test_colors() -> int:
    """Valida 50+ cores nomeadas e a sincronia CSS <-> JS."""
    css = CSS_FILE.read_text(encoding="utf-8")
    js = JS_FILE.read_text(encoding="utf-8")

    css_colors = dict(
        re.findall(
            r"--cp-color-([a-z0-9_]+)\s*:\s*(#[0-9a-fA-F]{6})\s*;",
            between(css, "/* BEGIN COLORS */", "/* END COLORS */"),
        )
    )
    js_colors = dict(
        re.findall(
            r'^\s*([a-z0-9_]+)\s*:\s*"(#[0-9a-fA-F]{6})"',
            between(js, "// BEGIN COLORS", "// END COLORS"),
            re.MULTILINE,
        )
    )

    check(len(css_colors) >= 50, f"themes.css tem só {len(css_colors)} cores nomeadas")
    check(len(js_colors) >= 50, f"themes.js tem só {len(js_colors)} cores nomeadas")
    check(
        set(css_colors) == set(js_colors),
        "paleta divergente entre themes.css e themes.js: "
        f"faltam no JS {sorted(set(css_colors) - set(js_colors))}, "
        f"faltam no CSS {sorted(set(js_colors) - set(css_colors))}",
    )
    for name in sorted(set(css_colors) & set(js_colors)):
        check(
            css_colors[name].lower() == js_colors[name].lower(),
            f"cor '{name}' divergente: CSS {css_colors[name]} x JS {js_colors[name]}",
        )
    return len(css_colors)


def test_themes() -> int:
    """Valida os 13 temas únicos e seus tokens obrigatórios."""
    css = CSS_FILE.read_text(encoding="utf-8")
    js = JS_FILE.read_text(encoding="utf-8")

    css_block = between(css, "/* BEGIN THEMES */", "/* END THEMES */")
    js_block = between(js, "// BEGIN THEMES", "// END THEMES")

    css_ids = re.findall(r'\[data-theme="([a-z-]+)"\]', css_block)
    js_ids = re.findall(r'^\s*"([a-z-]+)":\s*\{', js_block, re.MULTILINE)

    check(len(css_ids) == 13, f"themes.css deveria ter 13 temas, tem {len(css_ids)}")
    check(len(set(css_ids)) == len(css_ids), "themes.css tem temas duplicados")
    check(len(js_ids) == 13, f"themes.js deveria ter 13 temas, tem {len(js_ids)}")
    check(len(set(js_ids)) == len(js_ids), "themes.js tem temas duplicados")
    check(set(css_ids) == set(js_ids), "lista de temas divergente entre CSS e JS")
    check(set(css_ids) == set(THEME_IDS), f"temas esperados {THEME_IDS}, encontrados {sorted(set(css_ids))}")
    check('DEFAULT_THEME = "blood-carbon"' in js, "Blood Carbon deve ser o tema padrão")

    blocks = {
        match.group(1): match.group(2)
        for match in re.finditer(
            r'\[data-theme="([a-z-]+)"\]\s*\{(.*?)\}', css_block, re.DOTALL
        )
    }
    check(len(blocks) == 13, f"blocos de tema completos: {len(blocks)}/13")
    for theme_id, body in blocks.items():
        for token in ("--cp-bg:", "--cp-accent:", "--cp-accent-2:", "--cp-text:", "--cp-logo-filter:"):
            check(token in body, f"tema '{theme_id}' sem {token}")
    return len(blocks)


def test_logo_preserved() -> None:
    """A logo não pode ser esticada: contain + largura automática + filtro."""
    css = CSS_FILE.read_text(encoding="utf-8")
    match = re.search(r"\.cp-logo\s*\{(.*?)\}", css, re.DOTALL)
    check(match is not None, "regra .cp-logo não encontrada em themes.css")
    if not match:
        return
    body = match.group(1)
    check("object-fit: contain" in body, ".cp-logo precisa de object-fit: contain")
    check("width: auto" in body, ".cp-logo precisa de width: auto (nunca deformar)")
    check("max-width: 100%" in body, ".cp-logo precisa de max-width: 100%")
    check(
        "filter: var(--cp-logo-filter" in body,
        ".cp-logo precisa aplicar o filtro de tinta do tema",
    )


def test_js_api() -> None:
    """Confere a API pública do themes.js."""
    js = JS_FILE.read_text(encoding="utf-8")
    for name in (
        "applyTheme",
        "applyCustomColor",
        "normalizeHex",
        "parseColor",
        "hexToRgb",
        "rgbToHex",
        "hexToHsl",
        "hslToHex",
        "contrastText",
        "logoFilterFor",
        "getFavorites",
        "saveFavorite",
        "removeFavorite",
        "createThemePicker",
        "createColorPicker",
        "window.CarbonThemes",
    ):
        check(re.search(rf"\b{re.escape(name)}\b", js) is not None, f"themes.js sem '{name}'")


def test_i18n() -> str:
    """Valida tradução, fallback PT-BR e detecção de idioma."""
    check(i18n.t("app_name", "pt") == "Carbon Pulse", "app_name em pt")
    check(i18n.t("theme", "en") == "Theme", "theme em en")
    check(i18n.t("theme", "de") == "Farbschema", "theme em de")
    pt_theme = i18n.t("theme", "pt")
    check(i18n.t("theme", "xx") == pt_theme, "idioma desconhecido deve cair no fallback pt")
    check(i18n.t("__missing__") == "__missing__", "chave inexistente devolve a própria chave")
    check(i18n.t("__missing__", default="?") == "?", "default para chave inexistente")
    check(i18n.t("items_selected", "pt", count=3) == "3 selecionado(s)", "formatação {count}")
    check(i18n.normalize_language("pt-BR") == "pt", "normalização pt-BR")
    check(i18n.normalize_language("en_US.UTF-8") == "en", "normalização en_US.UTF-8")
    check(i18n.normalize_language("French_France") == "fr", "normalização French_France")
    check(i18n.normalize_language("klingon") is None, "idioma não suportado deve ser None")
    check(set(i18n.available_languages()) == set(LANGS), "available_languages")
    detected = i18n.detect_system_language()
    check(detected in LANGS, f"detect_system_language devolveu '{detected}'")
    for lang in LANGS:
        check(bool(i18n.t("app_tagline", lang)), f"app_tagline vazio em {lang}")
    translator = i18n.Translator("en")
    check(translator.language == "en", "Translator inicia em en")
    translator.set_language("de")
    check(translator.t("btn_apply") == "Anwenden", "Translator troca de idioma")
    return detected


def main() -> int:
    """Executa tudo e imprime as contagens."""
    languages, keys = test_languages_json()
    colors = test_colors()
    themes = test_themes()
    test_logo_preserved()
    test_js_api()
    detected = test_i18n()

    print("=" * 62)
    print("CARBON PULSE • A13 • temas, cores e idiomas")
    print(f"Idiomas: {languages}  •  Chaves por idioma: {keys}")
    print(f"Cores nomeadas: {colors}")
    print(f"Temas únicos: {themes}")
    print(f"Idioma detectado no sistema: {detected}")
    if _failures:
        print(f"\nFALHAS ({len(_failures)}):")
        for failure in _failures:
            print(f"  - {failure}")
        return 1
    print("\nOK: todos os testes passaram.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
