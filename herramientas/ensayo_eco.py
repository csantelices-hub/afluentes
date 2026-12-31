"""Ensayo de «eco» y «dónde apareció primero» con los datos de un día. Solo lee y muestra: no guarda, no publica.

El registro de GitHub es público: nunca se imprime texto ni enlaces de Instagram."""
import datetime as dt
import json
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from afluentes import eco, lectura, main, metricas  # noqa: E402
from afluentes.comun import USO_IA  # noqa: E402

logging.disable(logging.INFO)  # el registro nombra grupos con su titular, que puede ser de Instagram
fecha = dt.date.fromisoformat(sys.argv[1])
lectura.escribir = lambda *a, **k: {}  # la minuta no cambia: no se gasta IA en ella
original, extra = metricas.calcular_narrativas, {}


def con_detalle(narrativas, *a, **k):
    t = time.time()
    salida = original(narrativas, *a, **k)
    inicio = (fecha - dt.timedelta(days=6)).isoformat()
    base = k["base_eco"]
    for r in salida:
        vieja = min(r["_arts"], key=lambda x: x["fecha"])["nicho"]  # lo que mostraba el tablero
        solo = metricas.aparicion([x for x in r["_arts"] if x["nicho"] in r["nichos"]], inicio)
        ig = [x for x in r["_arts"] if x.get("canal") == "instagram"]
        extra[r["id"]] = {"entrada": vieja, "solo_alcanzados": solo, "arts": [[x["fuente"], x["nicho"], x["fecha"], x.get("canal")] for x in r["_arts"]],
                          "ig": [[x["fuente"], x["fecha"], x["interacciones"], base["normal"].get(x["fuente"])] for x in ig]}
    print("segundos del cálculo:", round(time.time() - t, 1), "cuentas con referencia:", len(base["normal"]),
          "nivel por día:", {d: round(v, 2) for d, v in sorted(base["nivel"].items())})
    # Con esto el cálculo se puede repetir sin la clave ni la IA: solo números por cuenta.
    print("BASE " + json.dumps({"normal": base["normal"], "nivel": base["nivel"],
                                "semana": {f: [round(x, 3) for x in v] for f, v in base["semana"].items()}}, ensure_ascii=False))
    return salida


metricas.calcular_narrativas = con_detalle
t = time.time()
eco.preparar(fecha)
print("segundos de la referencia:", round(time.time() - t, 1))
datos = main.correr(con_red=False, fecha=fecha)
print("USO_IA", json.dumps(USO_IA))
for r in datos["narrativas"]:
    r = {k: v for k, v in r.items() if not k.startswith("_")}
    r["titulares"] = [x for x in r["titulares"] if x["canal"] != "instagram"]
    r["cuentas"] = [{k: v for k, v in c.items() if k != "enlace"} for c in r["cuentas"]]
    print("NARRATIVA " + json.dumps(r | {"extra": extra[r["id"]]}, ensure_ascii=False))
