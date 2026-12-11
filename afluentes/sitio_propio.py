"""Respaldo para las fuentes que Google Noticias no encuentra: leer el propio sitio.

Para cada sitio se busca, una vez, su feed (RSS/Atom) o su mapa del sitio (sitemap), y lo que se
encuentre queda guardado en data/estado/sitios_propios.json para no buscarlo de nuevo cada día:

1. Feed declarado en la portada (<link rel="alternate" type="application/rss+xml">).
2. Rutas habituales de feed (/feed/, /rss, /feed.xml…), que casi todos los WordPress tienen aunque no lo muestren.
3. Sitemap de noticias (trae el título) o sitemap común (se toman las páginas con fecha reciente y se lee
   su título; como máximo `MAX_PAGINAS` por sitio).

Si un sitio no tiene nada de eso, no se vuelve a buscar hasta 14 días después.
"""
from __future__ import annotations

import datetime as dt
import html
import re
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET

import feedparser
import requests

from .comun import hoy

CABECERAS = {"User-Agent": "Mozilla/5.0 (compatible; Afluentes/1.0; observatorio de narrativas)"}
RUTAS_FEED = ("/feed/", "/rss", "/rss.xml", "/feed.xml", "/index.xml", "/atom.xml", "/?feed=rss2")
RUTAS_SITEMAP = ("/news-sitemap.xml", "/sitemap_news.xml", "/sitemap-news.xml", "/post-sitemap.xml",
                 "/sitemap_index.xml", "/wp-sitemap.xml", "/sitemap.xml")
NO_POSTS = re.compile(r"(page|categor|tag|author|autor|product|producto|attachment|taxonom|user)", re.I)
MAX_PAGINAS = 5
REINTENTAR_DIAS = 14
TIEMPO = (6, 15)          # segundos para conectar y para recibir: un sitio lento no frena la corrida
TOPE_BUSQUEDA = 40        # segundos como máximo buscando el feed o sitemap de un sitio
MAX_BUSQUEDAS = 60        # sitios nuevos que se buscan por corrida (el resto, en las siguientes)
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9", "n": "http://www.google.com/schemas/sitemap-news/0.9"}


_hilo = threading.local()


class SinTiempo(Exception):
    pass


def _get(url: str, timeout=None):
    """GET sin reintentos (aquí un sitio caído se deja para otra corrida) y con plazo por sitio."""
    fin = getattr(_hilo, "fin", None)
    if fin and time.time() > fin:
        raise SinTiempo(url)
    s = getattr(_hilo, "s", None)
    if s is None:
        s = _hilo.s = requests.Session()
    return s.get(url, headers=CABECERAS, timeout=TIEMPO, allow_redirects=True)


def _es_feed(url: str) -> bool:
    try:
        r = _get(url)
        if r.status_code != 200 or b"<" not in r.content[:500]:
            return False
        return len(feedparser.parse(r.content).entries) > 0
    except Exception:
        return False


def _xml(url: str):
    r = _get(url)
    if r.status_code != 200 or b"<" not in r.content[:300]:
        return None
    try:
        return ET.fromstring(r.content)
    except ET.ParseError:
        return None


def _fecha_feed(e) -> str | None:
    p = e.get("published_parsed") or e.get("updated_parsed")
    return dt.date(*p[:3]).isoformat() if p else None


def _bases(dominio: str) -> tuple[str, str]:
    """('https://sitio.cl', '/seccion') para dominios con ruta, como 'medio.cl/opinion'."""
    host, _, ruta = dominio.partition("/")
    return f"https://{host}", ("/" + ruta.strip("/")) if ruta else ""


def descubrir(dominio: str) -> dict:
    """Busca el feed o el sitemap del sitio. Devuelve {'feed': url} o {'sitemap': url} o {}."""
    base, ruta = _bases(dominio)
    # 1. feed declarado en la portada (o en la sección)
    try:
        r = _get(base + ruta, timeout=25)
        if r.status_code < 400:
            base = f"{urllib.parse.urlparse(r.url).scheme}://{urllib.parse.urlparse(r.url).netloc}"
            for m in re.finditer(r"<link[^>]+>", r.text[:300000], re.I):
                etiqueta = m.group(0)
                if re.search(r"application/(rss|atom)\+xml", etiqueta, re.I) and "comments" not in etiqueta.lower():
                    href = re.search(r'href=["\']([^"\']+)', etiqueta)
                    if href:
                        url = urllib.parse.urljoin(r.url, html.unescape(href.group(1)))
                        if _es_feed(url):
                            return {"feed": url}
    except (requests.ConnectionError, requests.Timeout, SinTiempo):
        return {}
    except Exception:
        pass
    # 2. rutas habituales de feed (primero dentro de la sección, si la hay)
    for prefijo in ([ruta, ""] if ruta else [""]):
        for r_feed in RUTAS_FEED:
            if _es_feed(base + prefijo + r_feed):
                return {"feed": base + prefijo + r_feed}
    # 3. sitemap
    for r_map in RUTAS_SITEMAP:
        try:
            if _xml(base + r_map) is not None:
                return {"sitemap": base + r_map}
        except Exception:
            continue
    return {}


def _titulo_pagina(url: str) -> str:
    try:
        texto = _get(url, timeout=20).text[:200000]
    except Exception:
        return ""
    m = (re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)', texto, re.I)
         or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:title', texto, re.I)
         or re.search(r"<title[^>]*>(.*?)</title>", texto, re.I | re.S))
    if not m:
        return ""
    titulo = html.unescape(re.sub(r"\s+", " ", m.group(1))).strip()
    # «Título de la nota | Nombre del sitio» → «Título de la nota»
    partes = re.split(r"\s+[|–—·]\s+|\s+-\s+(?=[^-]+$)", titulo)
    return partes[0].strip() if len(partes[0].split()) >= 4 else titulo


def _leer_sitemap(url: str, limite: str, ruta: str) -> list[dict]:
    raiz = _xml(url)
    if raiz is None:
        return []
    # índice de sitemaps: abrir los de publicaciones más recientes (no páginas, categorías ni productos)
    hijos = [(s.findtext("s:lastmod", "", NS), s.findtext("s:loc", "", NS)) for s in raiz.findall("s:sitemap", NS)]
    if hijos:
        hijos = [(f, l) for f, l in hijos if l and not NO_POSTS.search(l.rsplit("/", 1)[-1])]
        urls = []
        for _, loc in sorted(hijos, reverse=True)[:2]:
            sub = _xml(loc)
            if sub is not None:
                urls += sub.findall("s:url", NS)
    else:
        urls = raiz.findall("s:url", NS)
    recientes = []
    for u in urls:
        loc = (u.findtext("s:loc", "", NS) or "").strip()
        fecha = (u.findtext("s:lastmod", "", NS) or u.findtext("n:news/n:publication_date", "", NS) or "")[:10]
        if not loc or not re.match(r"\d{4}-\d\d-\d\d$", fecha) or not (limite <= fecha <= hoy().isoformat()):
            continue
        camino = urllib.parse.urlparse(loc).path
        if camino.strip("/") == "" or (ruta and not camino.startswith(ruta)):
            continue
        recientes.append((fecha, loc, (u.findtext("n:news/n:title", "", NS) or "").strip()))
    recientes.sort(reverse=True)
    salida = []
    for fecha, loc, titulo in recientes[: MAX_PAGINAS * 3]:
        if not titulo:
            if sum(1 for s in salida if s.get("_leida")) >= MAX_PAGINAS:
                continue
            titulo = _titulo_pagina(loc)
            if not titulo:
                continue
            salida.append({"titulo": titulo, "enlace": loc, "fecha": fecha, "_leida": True})
        else:
            salida.append({"titulo": titulo, "enlace": loc, "fecha": fecha})
    for s in salida:
        s.pop("_leida", None)
    return salida


def _leer_feed(url: str, limite: str) -> list[dict]:
    r = _get(url, timeout=30)
    r.raise_for_status()
    salida = []
    for e in feedparser.parse(r.content).entries:
        fecha = _fecha_feed(e)
        if e.get("title") and fecha and fecha >= limite:
            salida.append({"titulo": html.unescape(e["title"]).strip(), "enlace": e.get("link", ""), "fecha": fecha})
    return salida


_busquedas = {"n": 0}
_cupo_lock = threading.Lock()


def _cupo() -> bool:
    with _cupo_lock:
        if _busquedas["n"] >= MAX_BUSQUEDAS:
            return False
        _busquedas["n"] += 1
        return True


def reiniciar_cupo() -> None:
    _busquedas["n"] = 0


def leer(dominio: str, dias: int, memoria: dict | None) -> tuple[list[dict], dict]:
    """Publicaciones de los últimos `dias` leídas del propio sitio.
    `memoria` es lo que se encontró antes para este sitio; devuelve (publicaciones, memoria actualizada)."""
    limite = (hoy() - dt.timedelta(days=dias)).isoformat()
    memoria = dict(memoria or {})
    hace = (hoy() - dt.date.fromisoformat(memoria["buscado"])).days if memoria.get("buscado") else None
    if not (memoria.get("feed") or memoria.get("sitemap")) and (hace is None or hace >= REINTENTAR_DIAS):
        if not _cupo():
            return [], memoria
        _hilo.fin = time.time() + TOPE_BUSQUEDA
        try:
            memoria = descubrir(dominio) | {"buscado": hoy().isoformat()}
        finally:
            _hilo.fin = None
        if not (memoria.get("feed") or memoria.get("sitemap")):
            return [], memoria
    _, ruta = _bases(dominio)
    _hilo.fin = time.time() + TOPE_BUSQUEDA
    try:
        if memoria.get("feed"):
            return _leer_feed(memoria["feed"], limite), memoria
        if memoria.get("sitemap"):
            return _leer_sitemap(memoria["sitemap"], limite, ruta), memoria
    except (requests.ConnectionError, requests.Timeout, SinTiempo):
        return [], memoria  # falla pasajera: se intenta de nuevo mañana con lo mismo
    except Exception:
        # el feed o sitemap guardado dejó de funcionar: se vuelve a buscar en la próxima corrida
        return [], {"buscado": (hoy() - dt.timedelta(days=REINTENTAR_DIAS)).isoformat()}
    finally:
        _hilo.fin = None
    return [], memoria
