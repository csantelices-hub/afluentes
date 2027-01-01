"""Ensayo: qué responde la IA en los grupos que quedaron sin nombre el 1-ene-2027. Solo lee y muestra; no guarda ni publica.

El registro de GitHub es público: se imprime la forma de la respuesta y el nombre que inventa la IA, nunca titulares."""
import datetime as dt
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from afluentes import marcos, narrativas, seleccion, vigia  # noqa: E402
from afluentes.comun import USO_IA, ajustes, articulos_recientes  # noqa: E402

logging.disable(logging.CRITICAL)
fecha, veces = dt.date(2027, 1, 1), int(sys.argv[1])
cfg = ajustes()
v = cfg["ventana_dias"]
arts = articulos_recientes(v, fecha)
previos = [a for a in articulos_recientes(v, fecha - dt.timedelta(days=v))]
from afluentes import agenda  # noqa: E402
agenda.clasificar(arts + previos)
todas = marcos.fusionar(narrativas.detectar(fecha, arts, previos), registro=[])
todas = narrativas.dividir_grandes(todas, previos, registro=[])
arriba, _ = seleccion.bloques(cfg)
hechos = vigia.omitidos(arts + previos, [], fecha, {}, lambda h: seleccion.bloque(h, arriba), vigia.BASE | cfg["vigia"])
quiero = {"medi-d94a43e7bcf3", "ener-6570b4f77576", "vivi-8a75bb278dd9"}
grupos = [n for n in todas if n["id"] in quiero]
cand = list(map(vigia.como_candidata, hechos))
print("vigía:", [(c["id"], c["palabras"][0], len({a["fuente"] for a in c["articulos"]})) for c in cand][:25])


def de_desempleo(c):
    return sum(any(x in a["titulo"].lower() for x in ("desemple", "desocup")) for a in c["articulos"]) / len(c["articulos"])


grupos += sorted([c for c in cand if de_desempleo(c) > 0.5], key=de_desempleo)[-1:]
print("grupos:", [(n["id"], len({a["fuente"] for a in n["articulos"]}), len(n["articulos"])) for n in grupos], "de", len(todas))
original = marcos.preguntar_claude


def mirando(tarea, prompt, *a, **k):
    texto = original(tarea, prompt, *a, **k)
    try:
        d = marcos.extraer_json(texto)
        if "dentro" in d:
            print("   cuáles tratan de eso:", len(d["dentro"]))
        elif "coherente" not in d:
            print("   solo el nombre:", repr(d.get("nombre")), "| ruido", d.get("ruido"))
        else:
            print("   respuesta:", len(texto), "letras; claves", list(d), "| coherente", d.get("coherente"), "| ajenos", len(d.get("fuera") or []),
              "| ruido", d.get("ruido"), "| nombre", repr(d.get("nombre")), "| resumen", len(str(d.get("resumen") or "")))
    except Exception as exc:
        print("   respuesta mal formada:", len(texto), "letras;", type(exc).__name__)
    return texto


# Se fuerza la respuesta defectuosa (coherente, todo ajeno, sin nombre) para probar solo el camino nuevo con la IA real.
def con_falla(tarea, prompt, *a, **k):
    if "¿Qué noticia" in prompt or "¿Cuáles tratan" in prompt:
        return mirando(tarea, prompt, *a, **k)
    return json.dumps({"coherente": True, "fuera": list(range(40)), "nombre": "", "marco": "economia", "ruido": "servicio"})


import random  # noqa: E402

marcos.preguntar_claude = con_falla
cliente = marcos._cliente()
rng = random.Random(5)
revueltos = [a for a in arts if a.get("tema") == "economia"]
# Mezclas inventadas: 40 titulares de economía al azar, y 12 del desempleo entre 28 al azar. Deben quedar fuera.
des = next(n for n in grupos if n["id"].startswith("econ-v"))
grupos = [des] + [n for n in grupos if n["id"].startswith("vivi")]
grupos.append({"id": "mezcla-azar", "tema": "economia", "palabras": [], "articulos": rng.sample(revueltos, 40)})
grupos.append({"id": "mezcla-30%", "tema": "economia", "palabras": [], "articulos": des["articulos"][:12] + rng.sample(revueltos, 28)})
for n in grupos if cliente else []:
    print("GRUPO", n["id"], "titulares en la muestra:", len(marcos._muestra(n)))
    for _ in range(5 if n["id"].startswith("vivi") else veces):
        try:
            r = marcos._con_claude(cliente, cfg["modelo_ia"], n)
            print("  =>", r["nombre"], "|", "QUEDA" if r["coherente"] else "FUERA", "|", r["_motivo"])
        except Exception as exc:
            print("  => FUERA, falló:", str(exc)[:80])
print("USO_IA", json.dumps(USO_IA))
