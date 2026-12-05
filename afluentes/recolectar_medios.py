"""Recolecta los titulares recientes de cada fuente web de las canastas.

Usa la búsqueda RSS pública de Google Noticias filtrada por dominio, así no
hace falta conocer el RSS propio de cada medio. Solo guarda titulares, enlaces
y fechas: nunca datos de personas.
"""
from __future__ import annotations

import datetime as dt
import time
import urllib.parse

import feedparser
import requests

from .comun import DATOS, ajustes, anexar_jsonl, escribir_json, hoy, leer_jsonl, log, nichos

URL = "https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={gl}:{lang}"
CABECERAS = {"User-Agent": "Afluentes/0.1 (observatorio de narrativas; contacto en el repositorio)"}


def fuentes_web():
    """Recorre todas las fuentes con dominio, con su nicho."""
    for nid, nicho in nichos().items():
        for f in nicho.get("fuentes") or []:
            if f.get("dominio"):
                yield nid, f


def consultar(dominio: str, dias: int = 2) -> list[dict]:
    cfg = ajustes()
    q = urllib.parse.quote(f"site:{dominio} when:{dias}d")
    url = URL.format(q=q, hl=cfg["idioma"], gl=cfg["pais"], lang=cfg["idioma"].split("-")[0])
    r = requests.get(url, headers=CABECERAS, timeout=30)
    r.raise_for_status()
    feed = feedparser.parse(r.content)
    salida = []
    for e in feed.entries:
        titulo = e.get("title", "").strip()
        fuente_rss = (e.get("source") or {}).get("title", "")
        if fuente_rss and titulo.endswith(" - " + fuente_rss):
            titulo = titulo[: -len(" - " + fuente_rss)]
        if not titulo:
            continue
        if e.get("published_parsed"):
            fecha = dt.date(*e.published_parsed[:3])
        else:
            fecha = hoy()
        salida.append({"titulo": titulo, "enlace": e.get("link", ""), "fecha": fecha.isoformat()})
    return salida


def recolectar(dias: int = 2) -> dict:
    por_dia: dict[str, list[dict]] = {}
    caidas, total = [], 0
    for nid, f in fuentes_web():
        try:
            items = consultar(f["dominio"], dias)
        except Exception as exc:  # una fuente caída no detiene el resto
            log.warning("No se pudo leer %s: %s", f["dominio"], exc)
            caidas.append({"fuente": f["nombre"], "nicho": nid, "motivo": "error"})
            continue
        if not items:
            caidas.append({"fuente": f["nombre"], "nicho": nid, "motivo": "sin titulares"})
        for it in items:
            it.update({
                "fuente": f["nombre"], "dominio": f["dominio"], "nicho": nid,
                "secundario": f.get("secundario"), "region": f.get("region"),
            })
            por_dia.setdefault(it["fecha"], []).append(it)
            total += 1
        time.sleep(1)
    for dia, filas in por_dia.items():
        ruta = DATOS / "articulos" / f"{dia}.jsonl"
        ya = {a.get("enlace") for a in leer_jsonl(ruta)}
        nuevas = [f for f in filas if f["enlace"] not in ya]
        anexar_jsonl(ruta, nuevas)
    estado = {"fecha": hoy().isoformat(), "titulares": total, "fuentes_sin_datos": caidas}
    escribir_json(DATOS / "estado" / "fuentes.json", estado)
    log.info("Titulares nuevos: %s · fuentes sin datos: %s", total, len(caidas))
    return estado


if __name__ == "__main__":
    recolectar()
