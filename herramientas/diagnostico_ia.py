"""Diagnóstico de la IA en las narrativas: por qué cada candidata se queda o se descarta, y cómo se unen y agrupan.

Reproduce la selección de la corrida diaria (afluentes/seleccion.py: candidatas por bloque, IA, uniones, relleno y
complemento) con los datos ya guardados (no recolecta ni publica nada), y muestra por cada candidata qué decidió la
IA y por qué, las uniones, los casos, las narrativas que quedarían y las respuestas exactas de la IA.

Uso (necesita ANTHROPIC_API_KEY; en GitHub, acción «Diagnóstico IA»):
    python herramientas/diagnostico_ia.py [AAAA-MM-DD]
"""
from __future__ import annotations

import datetime as dt
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from afluentes import agenda, marcos, narrativas, seleccion  # noqa: E402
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
    cliente = marcos._cliente()
    if not cliente:
        sys.exit("Falta ANTHROPIC_API_KEY.")
    # Guarda la respuesta exacta de la IA para cada candidata (para revisar decisiones raras, como «mezcla 0 %»).
    respuestas = []
    original = marcos.preguntar_claude

    def con_registro(tarea, prompt, *a, **k):
        texto = original(tarea, prompt, *a, **k)
        respuestas.append({"tarea": tarea, "respuesta": texto[:1500]})
        return texto
    marcos.preguntar_claude = con_registro
    # La misma selección que la corrida diaria (afluentes/seleccion.py): bloques, relleno y complemento incluidos.
    eleccion = seleccion.elegir(todas, previos, cfg, arts, fecha)
    top = eleccion["top"]
    casos = marcos.asignar_casos(top, cliente)
    detalle = eleccion["uso"].pop("detalle", [])
    print(json.dumps({"fecha": fecha.isoformat(), "modelo": cfg["modelo_ia"], "candidatas": len(eleccion["candidatas"]),
                      "quedan": sum(1 for f in detalle if f.get("queda")), "confirmadas": eleccion["confirmadas"],
                      "uso": eleccion["uso"], "detalle": detalle,
                      "uniones_previas": previas, "divisiones": divisiones, "uniones": eleccion["uniones"],
                      "casos": casos,
                      "narrativas": [{"nombre": n.get("nombre"), "caso": n.get("caso"), "tema": n.get("tema"),
                                      "fuentes": len({a["fuente"] for a in n["articulos"]}),
                                      "resumen": n.get("resumen"), "publicaciones": len(n["articulos"]),
                                      # titulares al azar fijo (para ver qué quedó adentro: los agricultores, la prevención…)
                                      "titulares": [a["titulo"][:110] for a in
                                                    random.Random(0).sample(n["articulos"], min(12, len(n["articulos"])))]}
                                     for n in top],
                      "respuestas_ia": respuestas},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
