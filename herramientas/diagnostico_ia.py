"""Diagnóstico de la IA en las narrativas: por qué cada candidata se queda o se descarta, y cómo se unen y agrupan.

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
    previas = []
    todas = marcos.fusionar(narrativas.detectar(fecha, arts, previos), registro=previas)
    divisiones = []
    todas = narrativas.dividir_grandes(todas, previos, registro=divisiones)
    cand = narrativas.candidatas(todas, cfg["max_narrativas"] + cfg.get("narrativas_extra", 8),
                                 cfg.get("narrativas_tope_tema"), cfg.get("narrativas_tope", 3))
    cliente = marcos._cliente()
    if not cliente:
        sys.exit("Falta ANTHROPIC_API_KEY.")
    # Guarda la respuesta exacta de la IA para cada candidata (para revisar decisiones raras, como «mezcla 0 %»).
    respuestas = []
    original = marcos.preguntar_claude

    def con_registro(tarea, prompt, *a, **k):
        texto = original(tarea, prompt, *a, **k)
        if tarea == "narrativas":
            respuestas.append(texto)
        return texto
    marcos.preguntar_claude = con_registro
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
        n.update({k: res.get(k, "") for k in ("nombre", "busqueda", "marco", "resumen")})
        n["descartar"] = not queda
        filas.append({"respuesta_ia": (respuestas[-1] if respuestas else "")[:1500],
                      "tema": n.get("tema"), "nombre": res["nombre"], "coherente": res["coherente"], "motivo": motivo,
                      "muestra": len(muestra), "ajenos": len(fuera), "fuentes_antes": antes, "fuentes_despues": despues,
                      "queda": queda, "ejemplos": [a["titulo"][:90] for a in n["articulos"][:3]]})
    # Uniones y casos con el criterio vigente (sin el relleno de la corrida diaria).
    uniones = []
    top = marcos.unir_repetidas([n for n in cand if n.get("nombre") and not n.get("descartar")], uniones)
    top.sort(key=lambda n: len({a["fuente"] for a in n["articulos"]}), reverse=True)
    top = top[: cfg["max_narrativas"]]
    casos = marcos.asignar_casos(top, cliente)
    print(json.dumps({"fecha": fecha.isoformat(), "modelo": cfg["modelo_ia"], "candidatas": len(cand),
                      "quedan": sum(1 for f in filas if f.get("queda")), "detalle": filas,
                      "uniones_previas": previas, "divisiones": divisiones, "uniones": uniones, "casos": casos,
                      "narrativas": [{"nombre": n.get("nombre"), "caso": n.get("caso"), "tema": n.get("tema"),
                                      "fuentes": len({a["fuente"] for a in n["articulos"]})} for n in top]},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
