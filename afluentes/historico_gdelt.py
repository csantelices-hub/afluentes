"""Reconstruye unos 3 meses de titulares con el archivo público de GDELT.

Se corre una sola vez (o cuando se agregan fuentes nuevas) desde la acción
"Histórico" de GitHub. GDELT pide no más de una consulta cada 5 segundos, así
que puede tardar alrededor de una hora.
"""
from __future__ import annotations

import datetime as dt
import time

import requests

from .comun import DATOS, anexar_jsonl, hoy, leer_jsonl, log
from .recolectar_medios import CABECERAS, fuentes_web

URL = "https://api.gdeltproject.org/api/v2/doc/doc"


def consultar(dominio: str, desde: dt.date, hasta: dt.date) -> list[dict]:
    base, _, ruta = dominio.partition("/")
    params = {
        "query": f"domain:{base}",
        "mode": "artlist",
        "format": "json",
        "maxrecords": 250,
        "startdatetime": desde.strftime("%Y%m%d000000"),
        "enddatetime": hasta.strftime("%Y%m%d235959"),
    }
    r = requests.get(URL, params=params, headers=CABECERAS, timeout=60)
    r.raise_for_status()
    try:
        arts = r.json().get("articles", [])
    except ValueError:  # GDELT responde texto plano cuando no hay resultados
        return []
    salida = []
    for a in arts:
        if ruta and f"/{ruta}" not in a.get("url", ""):
            continue
        fecha = dt.datetime.strptime(a["seendate"][:8], "%Y%m%d").date()
        salida.append({"titulo": a.get("title", "").strip(), "enlace": a.get("url", ""), "fecha": fecha.isoformat()})
    return salida


def reconstruir(dias: int = 90, tramo: int = 14) -> None:
    fin = hoy()
    inicio = fin - dt.timedelta(days=dias)
    for nid, f in fuentes_web():
        desde = inicio
        while desde < fin:
            hasta = min(desde + dt.timedelta(days=tramo - 1), fin)
            try:
                items = consultar(f["dominio"], desde, hasta)
            except Exception as exc:
                log.warning("GDELT falló para %s (%s a %s): %s", f["dominio"], desde, hasta, exc)
                items = []
            por_dia: dict[str, list[dict]] = {}
            for it in items:
                if not it["titulo"]:
                    continue
                it.update({"fuente": f["nombre"], "dominio": f["dominio"], "nicho": nid,
                           "secundario": f.get("secundario"), "region": f.get("region"), "origen": "gdelt"})
                por_dia.setdefault(it["fecha"], []).append(it)
            for dia, filas in por_dia.items():
                ruta = DATOS / "articulos" / f"{dia}.jsonl"
                ya = {a.get("enlace") for a in leer_jsonl(ruta)}
                anexar_jsonl(ruta, [x for x in filas if x["enlace"] not in ya])
            log.info("%s %s→%s: %s titulares", f["dominio"], desde, hasta, len(items))
            desde = hasta + dt.timedelta(days=1)
            time.sleep(5.5)


if __name__ == "__main__":
    reconstruir()
