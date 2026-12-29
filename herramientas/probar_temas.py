"""Prueba fija del clasificador de temas: corre el prompt actual sobre muestras guardadas y mide el acuerdo.

Se corre en cada cambio del prompt (workflow «Probar temas»), para saber si mejoró o empeoró.
Muestras:
- herramientas/validacion/resultado_temas_gemini_16dic.json: 100 titulares con el tema que eligió Gemini a ciegas
  y si dudó; se compara en todos y en los casos claros (sin duda de Gemini).
- herramientas/validacion/codificacion_humana.json: titulares codificados por personas (tema y si es asunto público).
  No guarda el texto: cada fila trae fuente, fecha y una clave (sha256 de las 4 primeras palabras normalizadas), y el
  titular se busca en data/ (las de Instagram necesitan AFLUENTES_CLAVE). Se mide el tema y también el asunto público.
Imprime solo cifras agregadas y los pares de temas que más se confunden.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from afluentes import agenda  # noqa: E402
from afluentes.comun import articulos_recientes, normalizar, preguntar_claude  # noqa: E402

V = Path(__file__).resolve().parent / "validacion"


def clasificar(titulos: list[str]) -> list[tuple[str, bool]]:
    salida = []
    for i in range(0, len(titulos), 50):
        lote = [{"titulo": t} for t in titulos[i:i + 50]]
        salida += agenda._con_claude(lote)
    return salida


def medir(nombre: str, filas: list[dict], clave: str, claro=None) -> None:
    if not filas:
        print(f"\n{nombre}: sin titulares para medir")
        return
    # Temas unidos (trabajo y pensiones en economía, 29-dic-2026): lo codificado con el id viejo cuenta con el nuevo.
    filas = [dict(f, **{clave: agenda.unido(f[clave])}) for f in filas]
    res = clasificar([f["titulo"] for f in filas])
    # Tema nuevo estilo_vida (28-dic-2026): lo que la persona codificó como «otros» antes de que existiera no se
    # cuenta como acuerdo ni como error hasta recodificarlo; se informa aparte.
    nuevo = [(r, f) for r, f in zip(res, filas) if f[clave] == "otros" and r[0] == "estilo_vida"]
    if nuevo:
        print(f"\n{nombre}: {len(nuevo)} que la persona puso en «otros» y la IA en «estilo_vida» (tema nuevo): "
              "no se cuentan hasta recodificarlos")
        pares_ok = [(r, f) for r, f in zip(res, filas) if not (f[clave] == "otros" and r[0] == "estilo_vida")]
        res, filas = [r for r, _ in pares_ok], [f for _, f in pares_ok]
    igual = [r[0] == f[clave] for r, f in zip(res, filas)]
    print(f"\n{nombre}: {sum(igual)} de {len(filas)} iguales ({100 * sum(igual) / len(filas):.0f} %)")
    sin_duda = [(ok, r, f) for ok, r, f in zip(igual, res, filas) if not r[1]]
    print(f"  la IA dudó en {len(filas) - len(sin_duda)}; sin esas: {sum(x[0] for x in sin_duda)} de {len(sin_duda)}")
    if claro:
        c = [(ok, f) for ok, f in zip(igual, filas) if claro(f)]
        print(f"  casos claros: {sum(x[0] for x in c)} de {len(c)}")
    pares = Counter((f[clave], r[0]) for ok, r, f in zip(igual, res, filas) if not ok)
    print("  confusiones más comunes (esperado -> IA):", ", ".join(f"{a}->{b} ({n})" for (a, b), n in pares.most_common(8)))


def clave(titulo: str) -> str:
    return hashlib.sha256(" ".join(re.findall(r"[a-z0-9]+", normalizar(titulo))[:4]).encode()).hexdigest()[:16]


def con_titulos(filas: list[dict]) -> list[dict]:
    """Agrega el titular a cada fila buscándolo en data/ por fuente, fecha y clave. Las que no aparecen se omiten."""
    fechas = sorted(f["fecha"] for f in filas)
    hasta = dt.date.fromisoformat(fechas[-1])
    dias = (hasta - dt.date.fromisoformat(fechas[0])).days + 1
    idx = {}
    for a in articulos_recientes(dias, hasta):
        idx.setdefault((a.get("fuente"), a["fecha"], clave(a["titulo"])), a["titulo"])
    salida = [dict(f, titulo=idx[k]) for f in filas if (k := (f["fuente"], f["fecha"], f["clave"])) in idx]
    print(f"\nTitulares encontrados en data/: {len(salida)} de {len(filas)}")
    return salida


def medir_publico(filas: list[dict]) -> None:
    filas = [f for f in filas if f.get("publico") in ("si", "no")]
    if not filas:
        print("\nAsunto público: sin titulares para medir")
        return
    marcas = []
    for i in range(0, len(filas), 80):
        lote = filas[i:i + 80]
        lista = "\n".join(f"{k}. {f['titulo'][:160]}" for k, f in enumerate(lote))
        prompt = agenda.DEFINICION_PUBLICO + "\n\n" + lista + "\n\nResponde solo con un objeto JSON {\"número\": 1 o 0} para todos."
        texto = preguntar_claude("prueba_publico", prompt, 12 * len(lote) + 100)
        res = json.loads(texto[texto.find("{"): texto.rfind("}") + 1])
        marcas += [str(res.get(str(k))) == "1" for k in range(len(lote))]
    pares = Counter((f["publico"], "si" if m else "no") for f, m in zip(filas, marcas))
    iguales = pares[("si", "si")] + pares[("no", "no")]
    print(f"\nAsunto público ({len(filas)} con Sí o No de la persona): {iguales} iguales ({100 * iguales / len(filas):.0f} %)")
    print(f"  persona Sí / IA No: {pares[('si', 'no')]}; persona No / IA Sí: {pares[('no', 'si')]}")


def main() -> None:
    print(f"Prompt de temas, versión {agenda.VERSION_TEMAS}")
    g = json.loads((V / "resultado_temas_gemini_16dic.json").read_text(encoding="utf-8"))
    medir("Contra Gemini (100 titulares)", g, "gemini", claro=lambda f: str(f.get("duda_gemini", "")).lower().startswith("n"))
    h = V / "codificacion_humana.json"
    if h.exists():
        datos = json.loads(h.read_text(encoding="utf-8"))
        filas = con_titulos(datos["filas"])
        medir(f"Contra persona {datos.get('persona', '')} (tema)", [f for f in filas if f.get("tema")], "tema")
        medir_publico(filas)


if __name__ == "__main__":
    main()
