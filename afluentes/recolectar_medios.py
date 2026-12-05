"""Recolecta lo publicado por cada fuente de las canastas, por todos sus canales.

Por fuente, en este orden:
  - sitio web: su RSS propio si lo tiene; si no, Google Noticias filtrado por
    dominio; si Google no trae nada, GDELT como red de respaldo.
  - YouTube: el feed público del canal (títulos y vistas).
  - Instagram: lo hace instagram.py (necesita el secreto IG_TOKEN).

Solo guarda títulos, enlaces, fechas y conteos agregados: nunca datos de personas.
Cada corrida actualiza data/estado/salud_fuentes.json, que dice qué canal de
qué fuente no está trayendo datos.
"""
from __future__ import annotations

import datetime as dt
import re
import time
import urllib.parse

import feedparser
import requests

from .comun import DATOS, ajustes, anexar_jsonl, escribir_json, hoy, leer_json, leer_jsonl, log, nichos

URL_GN = "https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={gl}:{lang}"
URL_YT = "https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
CABECERAS = {"User-Agent": "Afluentes/0.2 (observatorio de narrativas; contacto en el repositorio)"}
SALUD = DATOS / "estado" / "salud_fuentes.json"


def todas_las_fuentes():
    for nid, nicho in nichos().items():
        for f in nicho.get("fuentes") or []:
            yield nid, f


def fuentes_web():
    """Fuentes con sitio web (las que puede reconstruir GDELT)."""
    for nid, f in todas_las_fuentes():
        if f.get("dominio"):
            yield nid, f


def _fecha(e) -> str:
    p = e.get("published_parsed") or e.get("updated_parsed")
    return (dt.date(*p[:3]) if p else hoy()).isoformat()


def _feed(url: str) -> feedparser.FeedParserDict:
    r = requests.get(url, headers=CABECERAS, timeout=30)
    r.raise_for_status()
    return feedparser.parse(r.content)


def google_noticias(dominio: str, dias: int = 2) -> list[dict]:
    cfg = ajustes()
    q = urllib.parse.quote(f"site:{dominio} when:{dias}d")
    feed = _feed(URL_GN.format(q=q, hl=cfg["idioma"], gl=cfg["pais"], lang=cfg["idioma"].split("-")[0]))
    salida = []
    for e in feed.entries:
        titulo = e.get("title", "").strip()
        fuente_rss = (e.get("source") or {}).get("title", "")
        if fuente_rss and titulo.endswith(" - " + fuente_rss):
            titulo = titulo[: -len(" - " + fuente_rss)]
        if titulo:
            salida.append({"titulo": titulo, "enlace": e.get("link", ""), "fecha": _fecha(e)})
    return salida


def rss_propio(url: str, dias: int = 2) -> list[dict]:
    limite = (hoy() - dt.timedelta(days=dias)).isoformat()
    return [{"titulo": e.get("title", "").strip(), "enlace": e.get("link", ""), "fecha": _fecha(e)}
            for e in _feed(url).entries if e.get("title") and _fecha(e) >= limite]


def gdelt_reciente(dominio: str, dias: int = 2) -> list[dict]:
    from .historico_gdelt import consultar
    return consultar(dominio, hoy() - dt.timedelta(days=dias), hoy())


def canal_youtube(handle: str) -> str:
    """Convierte @nombre en el id del canal (UC...), con caché."""
    cache = leer_json(DATOS / "estado" / "youtube_ids.json", {})
    if handle in cache:
        return cache[handle]
    h = handle if handle.startswith("@") else "@" + handle
    r = requests.get(f"https://www.youtube.com/{urllib.parse.quote(h)}", headers=CABECERAS | {"Accept-Language": "es-CL"},
                     cookies={"CONSENT": "YES+1"}, timeout=30)
    r.raise_for_status()
    m = re.search(r'"(?:channelId|externalId)":"(UC[\w-]{22})"', r.text) or re.search(r"channel/(UC[\w-]{22})", r.text)
    if not m:
        raise ValueError("no se encontró el canal")
    cache[handle] = m.group(1)
    escribir_json(DATOS / "estado" / "youtube_ids.json", cache)
    return m.group(1)


def youtube(handle: str, dias: int = 2) -> list[dict]:
    limite = (hoy() - dt.timedelta(days=dias)).isoformat()
    salida = []
    for e in _feed(URL_YT.format(cid=canal_youtube(handle))).entries:
        if _fecha(e) < limite:
            continue
        vistas = (e.get("media_statistics") or {}).get("views")
        salida.append({"titulo": e.get("title", "").strip(), "enlace": e.get("link", ""), "fecha": _fecha(e),
                       "vistas": int(vistas) if vistas and str(vistas).isdigit() else None})
    return salida


def guardar(items: list[dict]) -> int:
    """Anexa por fecha de publicación, sin repetir enlaces ya guardados. Devuelve cuántos eran nuevos."""
    por_dia: dict[str, list[dict]] = {}
    for it in items:
        por_dia.setdefault(it["fecha"], []).append(it)
    nuevos = 0
    for dia, filas in por_dia.items():
        ruta = DATOS / "articulos" / f"{dia}.jsonl"
        ya = {a.get("enlace") for a in leer_jsonl(ruta)}
        filas = [f for f in filas if f["enlace"] and f["enlace"] not in ya]
        anexar_jsonl(ruta, filas)
        nuevos += len(filas)
    return nuevos


def con_fuente(items: list[dict], nid: str, f: dict, canal: str) -> list[dict]:
    for it in items:
        it.update({"fuente": f["nombre"], "nicho": nid, "secundario": f.get("secundario"), "region": f.get("region"),
                   "dominio": f.get("dominio"), "canal": canal})
    return items


def anotar_salud(salud: dict, f: dict, nid: str, canal: str, n: int | None, error: str | None = None) -> None:
    s = salud.setdefault(f["nombre"], {"nicho": nid, "canales": {}})
    s["nicho"] = nid
    c = s["canales"].setdefault(canal, {})
    c["revisado"] = hoy().isoformat()
    c["ultimo_conteo"] = n or 0
    c["error"] = error
    if n:
        c["ultimo_dato"] = hoy().isoformat()


def recolectar(dias: int = 2) -> dict:
    salud = leer_json(SALUD, {})
    todo, caidas = [], []
    for nid, f in todas_las_fuentes():
        if f.get("dominio") or f.get("rss"):
            items, error, via = [], None, "web"
            try:
                if f.get("rss"):
                    items, via = rss_propio(f["rss"], dias), "rss"
                if not items and f.get("dominio"):
                    items, via = google_noticias(f["dominio"], dias), "google"
                if not items and f.get("dominio"):
                    items, via = gdelt_reciente(f["dominio"], dias), "gdelt"
            except Exception as exc:
                error = str(exc)[:200]
                log.warning("Web de %s: %s", f["nombre"], exc)
            anotar_salud(salud, f, nid, "web", len(items), error)
            if not items:
                caidas.append({"fuente": f["nombre"], "nicho": nid, "canal": "web", "motivo": "error" if error else "sin titulares"})
            todo += con_fuente(items, nid, f, via)
            time.sleep(1)
        if f.get("youtube"):
            items, error = [], None
            try:
                items = youtube(f["youtube"], dias)
            except Exception as exc:
                error = str(exc)[:200]
                log.warning("YouTube de %s: %s", f["nombre"], exc)
                caidas.append({"fuente": f["nombre"], "nicho": nid, "canal": "youtube", "motivo": "error"})
            anotar_salud(salud, f, nid, "youtube", len(items), error)
            todo += con_fuente(items, nid, f, "youtube")
    nuevos = guardar(todo)
    escribir_json(SALUD, salud)
    estado = {"fecha": hoy().isoformat(), "titulares": nuevos, "fuentes_sin_datos": caidas}
    escribir_json(DATOS / "estado" / "fuentes.json", estado)
    log.info("Publicaciones nuevas: %s · canales sin datos: %s", nuevos, len(caidas))
    return estado


def silenciosas(dias: int = 7) -> list[dict]:
    """Canales que no traen nada hace `dias` días o más (o nunca han traído)."""
    limite = (hoy() - dt.timedelta(days=dias)).isoformat()
    salida = []
    for nombre, s in leer_json(SALUD, {}).items():
        for canal, c in s["canales"].items():
            if c.get("ultimo_dato", "0000") < limite:
                salida.append({"fuente": nombre, "nicho": s["nicho"], "canal": canal,
                               "ultimo_dato": c.get("ultimo_dato"), "error": c.get("error")})
    return salida


if __name__ == "__main__":
    recolectar()
