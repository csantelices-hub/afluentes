"""Prueba fija del clasificador de temas: corre el prompt actual sobre muestras guardadas y mide el acuerdo.

Se corre en cada cambio del prompt (workflow «Probar temas»), para saber si mejoró o empeoró.
Muestras:
- herramientas/validacion/resultado_temas_gemini_16dic.json: 100 titulares con el tema que eligió Gemini a ciegas
  y si dudó; se compara en todos y en los casos claros (sin duda de Gemini).
- herramientas/validacion/codificacion_humana.json (cuando exista): titulares codificados por personas.
Imprime solo cifras agregadas y los pares de temas que más se confunden.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from afluentes import agenda  # noqa: E402

V = Path(__file__).resolve().parent / "validacion"


def clasificar(titulos: list[str]) -> list[tuple[str, bool]]:
    salida = []
    for i in range(0, len(titulos), 50):
        lote = [{"titulo": t} for t in titulos[i:i + 50]]
        salida += agenda._con_claude(lote)
    return salida


def medir(nombre: str, filas: list[dict], clave: str, claro=None) -> None:
    res = clasificar([f["titulo"] for f in filas])
    igual = [r[0] == f[clave] for r, f in zip(res, filas)]
    print(f"\n{nombre}: {sum(igual)} de {len(filas)} iguales ({100 * sum(igual) / len(filas):.0f} %)")
    sin_duda = [(ok, r, f) for ok, r, f in zip(igual, res, filas) if not r[1]]
    print(f"  la IA dudó en {len(filas) - len(sin_duda)}; sin esas: {sum(x[0] for x in sin_duda)} de {len(sin_duda)}")
    if claro:
        c = [(ok, f) for ok, f in zip(igual, filas) if claro(f)]
        print(f"  casos claros: {sum(x[0] for x in c)} de {len(c)}")
    pares = Counter((f[clave], r[0]) for ok, r, f in zip(igual, res, filas) if not ok)
    print("  confusiones más comunes (esperado -> IA):", ", ".join(f"{a}->{b} ({n})" for (a, b), n in pares.most_common(8)))


def main() -> None:
    print(f"Prompt de temas, versión {agenda.VERSION_TEMAS}")
    g = json.loads((V / "resultado_temas_gemini_16dic.json").read_text(encoding="utf-8"))
    medir("Contra Gemini (100 titulares)", g, "gemini", claro=lambda f: str(f.get("duda_gemini", "")).lower().startswith("n"))
    h = V / "codificacion_humana.json"
    if h.exists():
        medir("Contra personas", json.loads(h.read_text(encoding="utf-8")), "tema")


if __name__ == "__main__":
    main()
