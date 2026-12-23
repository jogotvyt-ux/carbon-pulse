# -*- coding: utf-8 -*-
"""Ajustes pedidos: sem limite de 80% no botao manual, botao na aba RAM, Configuracoes por ultimo."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REL = []


def edit(rel, old, new, count=1):
    p = ROOT / rel
    t = p.read_text(encoding="utf-8")
    if old not in t:
        REL.append(f"FALHOU (nao achou): {rel}: {old[:70]!r}")
        return
    p.write_text(t.replace(old, new, count), encoding="utf-8")
    REL.append(f"OK: {rel}: {old[:60]!r}")


# ---------------------------------------------------------------- backend
edit("src/memory/ram_cleaner.py",
     "def clean(\n    mode: str = MODE_SMART,\n    config: dict | None = None,\n    confirm_advanced: bool = False,\n) -> dict:",
     "def clean(\n    mode: str = MODE_SMART,\n    config: dict | None = None,\n    confirm_advanced: bool = False,\n    force: bool = False,\n) -> dict:")

edit("src/memory/ram_cleaner.py",
     "    if mode == MODE_SMART and not needed:",
     "    if mode == MODE_SMART and not needed and not force:")

edit("src/memory/ram_cleaner.py",
     '        confirm_advanced=bool(payload.get("confirm_advanced")),\n    )',
     '        confirm_advanced=bool(payload.get("confirm_advanced")),\n        force=bool(payload.get("force")),\n    )')

# ---------------------------------------------------------------- ui ram
edit("ui/pages/ram.js",
     '<button type="button" class="ram-btn ram-btn-primary" data-action="smart"',
     '<button type="button" class="ram-btn ram-btn-primary" data-action="free-now" data-i18n="ram.free_now">Liberar memória RAM</button>\n      <button type="button" class="ram-btn ram-btn-ghost" data-action="smart"')

edit("ui/pages/ram.js",
     "      smart: $('[data-action=\"smart\"]', host),",
     "      smart: $('[data-action=\"smart\"]', host),\n      freeNow: $('[data-action=\"free-now\"]', host),")

edit("ui/pages/ram.js",
     "for (const button of [refs.smart, refs.advancedRun, refs.refresh])",
     "for (const button of [refs.freeNow, refs.smart, refs.advancedRun, refs.refresh])")

edit("ui/pages/ram.js",
     "    async function runClean(mode, confirmAdvanced) {",
     "    async function runClean(mode, confirmAdvanced, force) {")

edit("ui/pages/ram.js",
     "        const payload = { mode };",
     "        const payload = { mode };\n        if (force) payload.force = true;")

# idioma: adiciona a chave ram.free_now em todos os blocos
p = ROOT / "ui/pages/ram.js"
t = p.read_text(encoding="utf-8")
traducoes = iter(["Liberar memória RAM", "Free RAM now", "Liberar memoria RAM",
                  "Libérer la RAM", "RAM freigeben", "Libera memoria RAM"])


def _add(match):
    try:
        txt = next(traducoes)
    except StopIteration:
        txt = "Free RAM now"
    return f'"ram.free_now": "{txt}",\n    ' + match.group(0)


t2, n = re.subn(r'"ram\.smart":', _add, t)
if n:
    p.write_text(t2, encoding="utf-8")
REL.append(f"OK: ram.free_now adicionado em {n} bloco(s) de idioma")

# ---------------------------------------------------------------- nav: Configuracoes por ultimo
edit("ui/js/app.js",
     "    for (const page of pages.values()) {\n      const title = pageTitle(page);",
     "    const orderedPages = Array.from(pages.values()).sort((a, b) =>\n      (a.id === 'settings' ? 1 : 0) - (b.id === 'settings' ? 1 : 0));\n    for (const page of orderedPages) {\n      const title = pageTitle(page);")

# ---------------------------------------------------------------- verificacoes
print("\n".join(REL))
print()
ram_js = (ROOT / "ui/pages/ram.js").read_text(encoding="utf-8")
print("=== linhas de wiring encontradas ===")
for i, line in enumerate(ram_js.splitlines(), 1):
    if "runClean(" in line or "free-now" in line or "freeNow" in line:
        print(f"{i}: {line.strip()[:120]}")
