"""Diagnóstico de la IA en las narrativas: por qué cada candidata se queda o se descarta.

Reproduce los pasos de la corrida diaria hasta la clasificación con IA, con los datos ya guardados (no recolecta
ni publica nada), y muestra por cada candidata: cuántas fuentes tenía, qué respondió la IA (coherente, nombre,
cuántos titulares marcó como ajenos) y con cuántas fuentes quedó después de depurar.

Uso (necesita ANTHROPIC_API_KEY; en GitHub, acción «Diagnóstico IA»):
    python herramientas/diagnostico_ia.py [AAAA-MM-DD]
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from afluentes import agenda, marcos, narrativas  # noqa: E402
from afluentes.comun import ajustes, articulos_recientes, hoy  # noqa: E402


def main() -> None:
    fecha = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else hoy()
    cfg = ajustes()
    arts = articulos_recientes(cfg["ventana_dias"], fecha)
    previos = articulos_recientes(cfg["ventana_dias"], fecha.fromordinal(fecha.toordinal() - cfg["ventana_dias"]))
    agenda.clasificar(arts + previos)
    todas = marcos.fusionar(narrativas.detectar(fecha, arts, previos))
    cand = narrativas.candidatas(todas, cfg["max_narrativas"] + cfg.get("narrativas_extra", 8),
                                 cfg.get("narrativas_tope_tema"), cfg.get("narrativas_tope", 3))
    cliente = marcos._cliente()
    if not cliente:
        sys.exit("Falta ANTHROPIC_API_KEY.")
    filas = []
    for n in cand:
        antes = len({a["fuente"] for a in n["articulos"]})
        try:
            res = marcos._con_claude(cliente, cfg["modelo_ia"], n)
        except Exception as exc:
            filas.append({"tema": n.get("tema"), "fuentes_antes": antes, "error": str(exc)[:200],
                          "ejemplos": [a["titulo"][:90] for a in n["articulos"][:3]]})
            continue
        fuera, muestra, motivo = res.pop("_fuera"), res.pop("_muestra"), res.pop("_motivo", "")
        marcos.depurar(n, fuera, muestra)
        despues = len({a["fuente"] for a in n["articulos"]})
        queda = res["coherente"] and despues >= 3
        filas.append({"tema": n.get("tema"), "nombre": res["nombre"], "coherente": res["coherente"], "motivo": motivo,
                      "muestra": len(muestra), "ajenos": len(fuera), "fuentes_antes": antes, "fuentes_despues": despues,
                      "queda": queda, "ejemplos": [a["titulo"][:90] for a in n["articulos"][:3]]})
    print(json.dumps({"fecha": fecha.isoformat(), "modelo": cfg["modelo_ia"], "candidatas": len(cand),
                      "quedan": sum(1 for f in filas if f.get("queda")), "detalle": filas}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
