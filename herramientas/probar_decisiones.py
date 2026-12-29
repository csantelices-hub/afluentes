"""Prueba que la IA siga respetando las decisiones del equipo (config/correcciones_ia.yaml) cuando cambian las reglas.

Cada decisión de Cata tiene un caso con sus titulares reales (herramientas/validacion/casos_decisiones.json, que arma
herramientas/armar_casos_decisiones.py). Se prueba SIN esa decisión en las correcciones (se saca solo ese ejemplo o
ese par y quedan todos los demás): así se mide si las reglas generales bastan para llegar a lo que el equipo decidió,
y se detecta cuándo una regla nueva rompe una decisión anterior (el 28-dic, «leyes similares juntas» contradijo
«bono y reajuste separados» y se notó solo por una revisión a mano). Con la decisión puesta, el código la aplica
siempre que el nombre calce; esta prueba mira lo que pasa cuando el nombre de la IA no calza.

Qué se prueba en cada tipo:
- queda / fuera: la IA revisa los titulares como una candidata; queda si la confirma como una misma noticia.
- tema: la IA de temas clasifica los titulares; cuenta el tema de la mayoría.
- nombre: el nombre que pone la IA debe calzar con el corregido (mismas palabras principales).
- unir / no_unir: la IA de uniones decide si las dos narrativas van juntas. Se le pregunta siempre, aunque sus
  titulares se parezcan poco (en la corrida, un par muy distinto ni siquiera llega a la IA: eso lo mide el
  diagnóstico, que tiene todas las narrativas del día).

Uso (necesita ANTHROPIC_API_KEY y data/; en GitHub, acción «Probar decisiones»):
    python herramientas/probar_decisiones.py [--fallar]
Con --fallar, termina con error si alguna decisión no se respeta (la acción queda en rojo).
Costo: unas 45 llamadas a la IA (unos 200 mil tokens).
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from afluentes import agenda, comun, marcos  # noqa: E402
from afluentes.comun import ajustes, articulos_recientes  # noqa: E402
from herramientas.probar_temas import clave  # noqa: E402

RUTA = Path(__file__).resolve().parent / "validacion" / "casos_decisiones.json"


def _indice(casos: list[dict]) -> dict:
    fechas = [f["fecha"] for c in casos for k in ("filas", "filas_a", "filas_b") for f in c.get(k) or []]
    hasta = dt.date.fromisoformat(max(fechas))
    dias = (hasta - dt.date.fromisoformat(min(fechas))).days + 1
    idx = {}
    for a in articulos_recientes(dias, hasta):
        idx.setdefault((a.get("fuente"), a["fecha"], clave(a["titulo"])), a)
    return idx


def _arts(filas: list[dict], idx: dict) -> list[dict]:
    return [dict(idx[k]) for f in filas if (k := (f["fuente"], f["fecha"], f["clave"])) in idx]


def _sin(caso: dict):
    """Las correcciones del equipo sin la decisión que se prueba (todas las demás quedan)."""
    real = comun.correcciones()
    c = {k: list(v) for k, v in real.items()}
    if caso["tipo"] in ("unir", "no_unir"):
        c[caso["tipo"]] = [p for p in c[caso["tipo"]] if (p["a"], p["b"]) != (caso["a"], caso["b"])]
    else:
        c["ejemplos"] = [e for e in c["ejemplos"] if e["narrativa"] != caso["nombre"]]
    return lambda: c


def probar(caso: dict, idx: dict, cliente, modelo: str) -> dict:
    sin = _sin(caso)
    marcos.correcciones, agenda.correcciones = sin, sin
    try:
        if caso["tipo"] in ("unir", "no_unir"):
            a, b = _arts(caso["filas_a"], idx), _arts(caso["filas_b"], idx)
            if len(a) < 2 or len(b) < 2:
                return {"resultado": "sin titulares en data/"}
            na = {"id": "a", "nombre": caso["a"], "resumen": "", "articulos": a}
            nb = {"id": "b", "nombre": caso["b"], "resumen": "", "articulos": b}
            original = marcos.similitud_contenido
            marcos.similitud_contenido = lambda ns: np.array([[1, .3], [.3, 1]])  # que la IA decida siempre
            try:
                registro = []
                juntas = len(marcos.unir_repetidas([na, nb], registro)) == 1
            finally:
                marcos.similitud_contenido = original
            relacion = next((r.get("relacion") for r in registro if r.get("relacion")), "")
            return {"resultado": "juntas" if juntas else "separadas", "relacion": relacion,
                    "ok": juntas == (caso["tipo"] == "unir")}
        arts = _arts(caso["filas"], idx)
        if len(arts) < 3:
            return {"resultado": "sin titulares en data/"}
        if caso["tipo"] == "tema":
            temas = Counter(t for t, _ in agenda._con_claude(arts))
            tema, n = temas.most_common(1)[0]
            return {"resultado": tema, "nota": f"{n} de {len(arts)} titulares", "ok": tema == caso["esperado"]}
        n = {"id": "prueba", "articulos": arts, "tema": Counter(a.get("tema") for a in arts).most_common(1)[0][0]}
        res = marcos._con_claude(cliente, modelo, n)
        if caso["tipo"] == "nombre":
            nombre = res.get("nombre", "")
            return {"resultado": nombre, "ok": marcos.coincide(nombre, caso["esperado"])}
        queda = bool(res.get("coherente"))
        return {"resultado": "queda" if queda else "fuera", "nota": res.get("_motivo", ""),
                "ok": queda == (caso["esperado"] == "queda")}
    finally:
        marcos.correcciones, agenda.correcciones = comun.correcciones, comun.correcciones


def main() -> None:
    casos = json.loads(RUTA.read_text(encoding="utf-8"))["casos"]
    cliente = marcos._cliente()
    if not cliente:
        sys.exit("Falta ANTHROPIC_API_KEY.")
    idx = _indice(casos)
    # El tema de cada titular de los casos (casi todos ya están en la caché), para la regla de mayoría por tema.
    usados = {(f["fuente"], f["fecha"], f["clave"]) for c in casos for k in ("filas", "filas_a", "filas_b")
              for f in c.get(k) or []}
    agenda.clasificar([idx[k] for k in usados if k in idx])
    modelo = ajustes()["modelo_ia"]
    filas = []
    for caso in casos:
        if caso.get("omitir"):
            r = {"resultado": f"sin probar: {caso['omitir']}"}
            filas.append(caso | r)
            print(f"-     {caso['tipo']:7} {caso['nombre'][:70]:70}  {r['resultado']}")
            continue
        try:
            r = probar(caso, idx, cliente, modelo)
        except Exception as exc:  # una falla de la IA no es un acierto ni un error de la regla: se informa aparte
            r = {"resultado": f"la prueba falló: {str(exc)[:120]}"}
        filas.append(caso | r)
        marca = {True: "ok   ", False: "FALLA"}.get(r.get("ok"), "?    ")
        esperado = caso.get("esperado") or ("juntas" if caso["tipo"] == "unir" else "separadas")
        print(f"{marca} {caso['tipo']:7} {caso['nombre'][:70]:70}  esperado: {esperado} · IA: {r['resultado']}"
              + (f" ({r['relacion']})" if r.get("relacion") else "") + (f" · {r['nota']}" if r.get("nota") else ""))
    probadas = [f for f in filas if "ok" in f]
    bien = sum(f["ok"] for f in probadas)
    print(f"\nDecisiones respetadas sin su corrección: {bien} de {len(probadas)}"
          + (f" ({100 * bien / len(probadas):.0f} %)" if probadas else "")
          + f"; sin probar (sin titulares o falla de la IA): {len(filas) - len(probadas)}")
    for tipo, n in sorted(Counter(f["tipo"] for f in probadas if not f["ok"]).items()):
        print(f"  no respetadas, {tipo}: {n}")
    if "--fallar" in sys.argv and bien < len(probadas):
        sys.exit(1)


if __name__ == "__main__":
    main()
