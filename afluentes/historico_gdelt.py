"""Reconstruye unos 3 meses de titulares con el archivo público de GDELT.

Se corre una sola vez (o cuando se agregan fuentes nuevas) desde la acción
"Histórico" de GitHub, repartida en un trabajo por nicho. GDELT pide no más de
una consulta cada 5 segundos por IP.

GDELT entrega hasta 250 notas por consulta: en los medios grandes es una muestra,
no todo lo publicado. Para la agenda basta, porque compara proporciones.
"""
from __future__ import annotations

import datetime as dt
import time

import requests

from .comun import DATOS, anexar_jsonl, hoy, leer_jsonl, log
from .recolectar_medios import CABECERAS, fuentes_web

URL = "https://api.gdeltproject.org/api/v2/doc/doc"


class Saturado(Exception):
    """GDELT respondió 429 (demasiadas consultas) incluso después de esperar."""


def consultar(dominio: str, desde: dt.date, hasta: dt.date, esperas: tuple = (15, 45)) -> list[dict]:
    base, _, ruta = dominio.partition("/")
    params = {
        "query": f"domain:{base}",
        "mode": "artlist",
        "format": "json",
        "maxrecords": 250,
        "startdatetime": desde.strftime("%Y%m%d000000"),
        "enddatetime": hasta.strftime("%Y%m%d235959"),
    }
    # GDELT pide una consulta cada 5 segundos y a veces limita las IP compartidas de GitHub:
    # ante un 429 espera y reintenta dos veces antes de rendirse.
    for espera in (*esperas, None):
        r = requests.get(URL, params=params, headers=CABECERAS, timeout=60)
        if r.status_code != 429:
            break
        if espera is None:
            raise Saturado("GDELT limitó las consultas (429)")
        time.sleep(espera)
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


def reconstruir(dias: int = 90, tramo: int = 30, nicho: str | None = None) -> dict:
    """Devuelve el resumen de consultas. El 16-dic-2026 la acción marcó «éxito» con 990 de 1.025 consultas vacías y
    543 limitadas por GDELT: ahora el resumen decide si el trabajo falla (ver __main__)."""
    fin = hoy()
    inicio = fin - dt.timedelta(days=dias)
    seguidas = 0
    resumen = {"consultas": 0, "vacias": 0, "limitadas": 0, "fallidas": 0, "detenido": False}
    for nid, f in fuentes_web():
        if nicho and nid != nicho:
            continue
        desde = inicio
        while desde < fin:
            hasta = min(desde + dt.timedelta(days=tramo - 1), fin)
            resumen["consultas"] += 1
            try:
                items = consultar(f["dominio"], desde, hasta)
                seguidas = 0
            except Saturado:
                resumen["limitadas"] += 1
                seguidas += 1
                if seguidas >= 10:
                    log.warning("GDELT sigue limitando las consultas: se detiene el histórico y se guarda lo que hay.")
                    resumen["detenido"] = True
                    return resumen
                log.warning("GDELT limitó las consultas (%s seguidas): pausa de 2 minutos.", seguidas)
                time.sleep(120)
                items = []
            except Exception as exc:
                resumen["fallidas"] += 1
                log.warning("GDELT falló para %s (%s a %s): %s", f["dominio"], desde, hasta, exc)
                items = []
            if not items:
                resumen["vacias"] += 1
            por_dia: dict[str, list[dict]] = {}
            for it in items:
                if not it["titulo"]:
                    continue
                it.update({"fuente": f["nombre"], "dominio": f["dominio"], "nicho": nid,
                           "secundario": f.get("secundario"), "region": f.get("region"), "origen": "gdelt", "canal": "gdelt"})
                por_dia.setdefault(it["fecha"], []).append(it)
            for dia, filas in por_dia.items():
                ruta = DATOS / "articulos" / f"{dia}.jsonl"
                ya = {a.get("enlace") for a in leer_jsonl(ruta)}
                anexar_jsonl(ruta, [x for x in filas if x["enlace"] not in ya])
            log.info("%s %s→%s: %s titulares", f["dominio"], desde, hasta, len(items))
            desde = hasta + dt.timedelta(days=1)
            time.sleep(5.5)
    return resumen


def fallo(resumen: dict) -> str:
    """Motivo para marcar el trabajo como fallido, o "": no se disfraza de éxito un histórico casi vacío."""
    n = resumen["consultas"] or 1
    if resumen["detenido"]:
        return "GDELT siguió limitando las consultas y el histórico se detuvo"
    if (resumen["limitadas"] + resumen["fallidas"]) / n > 0.2:
        return f"{resumen['limitadas'] + resumen['fallidas']} de {resumen['consultas']} consultas limitadas o fallidas"
    if resumen["vacias"] / n > 0.8:
        return f"{resumen['vacias']} de {resumen['consultas']} consultas volvieron vacías"
    return ""


if __name__ == "__main__":
    import sys
    r = reconstruir(int(sys.argv[1]) if len(sys.argv) > 1 else 90, nicho=sys.argv[2] if len(sys.argv) > 2 else None)
    log.info("Resumen del histórico: %s", r)
    motivo = fallo(r)
    if motivo:
        log.error("Histórico incompleto: %s. Lo guardado se sube igual, pero no sirve para la serie.", motivo)
        sys.exit(2)
