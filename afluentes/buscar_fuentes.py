"""Busca y verifica fuentes: encuentra su sitio, Instagram, YouTube y feed reales, y
comprueba que hayan publicado en los últimos `dias`.

Entrada: un JSON con una lista de fuentes:
    {"id": "...", "nicho": "...", "nombre": "...",
     "dominio": "...", "instagram": "...", "youtube": "...",   # candidatos conocidos (opcionales)
     "buscar_web": true, "buscar_ig": true, "buscar_yt": true} # qué buscar si falta o falla

Cómo busca:
- Wikidata: sitio oficial (P856), Instagram (P2003) y canal de YouTube (P2397), si la
  entidad es de Chile.
- Buscadores (DuckDuckGo, y Bing si DuckDuckGo bloquea): el primer sitio que no sea red
  social, cuentas de instagram.com y, con buscar_yt, canales de youtube.com.
- El propio sitio: sus enlaces a Instagram y YouTube, y su feed RSS.

Cómo verifica:
- web: Google Noticias (site:, últimos `dias`), su feed, o el sitemap (lastmod).
- instagram: Business Discovery (nombre, seguidores y fecha de la última publicación).
- youtube: el feed público del canal.
Además compara el nombre de la fuente con el título del sitio o el nombre de la cuenta.

Uso: python -m afluentes.buscar_fuentes entrada.json salida.json [dias]
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import sys
import threading
import time
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

import requests

from .comun import hoy, log
from .recolectar_medios import CABECERAS, URL_YT, _feed, _fecha, google_noticias

SOCIALES = ("facebook.", "instagram.", "twitter.", "x.com", "youtube.", "youtu.be", "wikipedia.", "linkedin.",
            "tiktok.", "wikidata.", "spotify.", "flickr.", "threads.", "whatsapp.", "t.me", "pinterest.", "google.",
            "bing.", "duckduckgo.", "apple.com", "goo.gl", "bit.ly", "linktr.ee", "soundcloud.", "vimeo.", "issuu.")
IG_NO = {"p", "reel", "reels", "explore", "stories", "accounts", "tv", "about", "developer", "legal", "direct", "web", "sharer"}
PALABRAS_VACIAS = {"de", "del", "la", "las", "el", "los", "y", "e", "en", "por", "para", "a", "chile", "chilena", "chileno",
                   "fundacion", "corporacion", "club", "deportes", "deportivo", "radio", "revista", "diario", "oficial",
                   "the", "of", "cl", "sa", "s", "ltda", "ong", "asociacion", "instituto", "centro"}

_busq_lock = threading.Lock()
_busq_ultimo = [0.0]
_gn_lock = threading.Lock()
_ig_lock = threading.Lock()
IG_PAUSA = 35  # segundos entre llamadas: el tope real de esta cuenta es más bajo que el documentado
_estado = {"ig_limite": False, "ig_llamadas": 0}
SES = requests.Session()
SES.headers.update(CABECERAS | {"Accept-Language": "es-CL,es;q=0.9"})


# ---------------- utilidades ----------------

def norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def tokens(t: str) -> set[str]:
    return {w for w in norm(t).split() if w not in PALABRAS_VACIAS and len(w) > 1}


def parecido(nombre: str, *otros: str) -> float:
    """0 a 1: cuánto del nombre de la fuente aparece en el título, nombre de cuenta o dirección."""
    tn = tokens(nombre)
    if not tn:
        return 0.0
    mejor = 0.0
    for o in otros:
        if not o:
            continue
        to = tokens(o)
        compacto = norm(o).replace(" ", "")
        hits = sum(1 for w in tn if w in to or (len(w) >= 4 and w in compacto))
        mejor = max(mejor, hits / len(tn))
    return round(mejor, 2)


def dominio_de(url: str) -> str:
    p = urllib.parse.urlparse(url if "//" in url else "https://" + url)
    host = p.netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return host


def _get(url, **kw):
    kw.setdefault("timeout", 20)
    return SES.get(url, **kw)


# ---------------- búsqueda ----------------

def _turno_busqueda():
    with _busq_lock:
        espera = 2.5 - (time.time() - _busq_ultimo[0])
        if espera > 0:
            time.sleep(espera)
        _busq_ultimo[0] = time.time()


MOTORES = {
    "yahoo": ("https://search.yahoo.com/search", "p", {"ei": "UTF-8", "vl": "lang_es"}),
    "mojeek": ("https://www.mojeek.com/search", "q", {}),
    "brave": ("https://search.brave.com/search", "q", {"source": "web"}),
    "bing": ("https://www.bing.com/search", "q", {"setlang": "es", "cc": "CL"}),
    "ddg": ("https://html.duckduckgo.com/html/", "q", {"kl": "cl-es"}),
}
_motor_estado = {m: {"ok": 0, "vacio": 0, "bloqueado": False} for m in MOTORES}
_estado["motores"] = _motor_estado


def _extraer(motor: str, texto: str) -> list[str]:
    urls = []
    if motor == "yahoo":
        urls = [urllib.parse.unquote(u) for u in re.findall(r"/RU=([^/]+)/RK=", texto)]
    elif motor == "ddg":
        for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"', texto):
            u = html.unescape(m.group(1))
            if "uddg=" in u:
                u = urllib.parse.unquote(urllib.parse.parse_qs(urllib.parse.urlparse(u).query).get("uddg", [""])[0])
            urls.append(u)
    elif motor == "bing":
        urls = [html.unescape(u) for u in re.findall(r'<h2[^>]*><a[^>]+href="(https?://[^"]+)"', texto)]
    if not urls:  # genérico: enlaces externos en orden de aparición
        propio = urllib.parse.urlparse(MOTORES[motor][0]).netloc.split(".")[-2]
        for u in re.findall(r'href="(https?://[^"]+)"', texto):
            u = html.unescape(u)
            host = urllib.parse.urlparse(u).netloc
            if propio in host or any(x in host for x in ("yimg.", "bing.", "microsoft.", "brave.com", "mojeek", "yahoo.", "duckduckgo")):
                continue
            urls.append(u)
    return list(dict.fromkeys(urls))


def buscar(q: str) -> list[str]:
    """URLs de resultados. Prueba los buscadores en orden y salta los que bloquean."""
    for motor, (url, param, extra) in MOTORES.items():
        est = _motor_estado[motor]
        if est["bloqueado"]:
            continue
        _turno_busqueda()
        try:
            r = _get(url, params={param: q, **extra}, timeout=20)
        except requests.RequestException:
            continue
        bajo = r.text[:5000].lower()
        if r.status_code in (202, 403, 429, 503) or "captcha" in bajo or "anomaly" in bajo or "unusual traffic" in bajo:
            est["bloqueado"] = True
            log.warning("Buscador %s bloqueado (HTTP %s)", motor, r.status_code)
            continue
        urls = _extraer(motor, r.text)
        if urls:
            est["ok"] += 1
            est["vacio"] = 0
            return urls
        est["vacio"] += 1
        if est["vacio"] >= 4:
            est["bloqueado"] = True
            log.warning("Buscador %s no devuelve resultados; se deja de usar", motor)
    return []


def wikidata(nombre: str) -> list[dict]:
    try:
        r = _get("https://www.wikidata.org/w/api.php", params={"action": "wbsearchentities", "search": nombre, "language": "es",
                                                              "uselang": "es", "limit": 6, "format": "json"}).json()
        ids = [x["id"] for x in r.get("search", [])]
        if not ids:
            return []
        ents = _get("https://www.wikidata.org/w/api.php", params={"action": "wbgetentities", "ids": "|".join(ids),
                                                                 "props": "claims|descriptions|labels", "languages": "es|en",
                                                                 "format": "json"}).json().get("entities", {})
    except Exception as exc:
        log.warning("Wikidata %s: %s", nombre, exc)
        return []

    def vals(c, p):
        out = []
        for s in c.get(p, []):
            v = s.get("mainsnak", {}).get("datavalue", {}).get("value")
            if isinstance(v, dict):
                v = v.get("id") or v.get("text")
            if v:
                out.append(v)
        return out

    salida = []
    for qid in ids:
        e = ents.get(qid, {})
        c = e.get("claims", {})
        label = (e.get("labels", {}).get("es") or e.get("labels", {}).get("en") or {}).get("value", "")
        desc = (e.get("descriptions", {}).get("es") or e.get("descriptions", {}).get("en") or {}).get("value", "")
        chile = "Q298" in vals(c, "P17") or "Q298" in vals(c, "P27") or "chile" in norm(desc)
        salida.append({"qid": qid, "label": label, "desc": desc, "chile": chile, "web": vals(c, "P856"),
                       "ig": vals(c, "P2003"), "yt": vals(c, "P2397"), "parecido": parecido(nombre, label)})
    return salida


# ---------------- verificación ----------------

def _fechas_feed(url: str) -> list[str]:
    feed = _feed(url)
    return [_fecha(e) for e in feed.entries if e.get("published_parsed") or e.get("updated_parsed")]


def _sitemap_ultima(base: str) -> str | None:
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    for ruta in ("/sitemap_index.xml", "/sitemap.xml", "/wp-sitemap.xml", "/post-sitemap.xml"):
        try:
            r = _get(base + ruta, timeout=20)
            if r.status_code != 200 or b"<" not in r.content[:200]:
                continue
            raiz = ET.fromstring(r.content)
        except Exception:
            continue
        fechas = [x.text[:10] for x in raiz.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}lastmod") if x.text]
        # índice de sitemaps: abre los 3 con lastmod más reciente
        hijos = [(l.findtext("s:lastmod", "", ns), l.findtext("s:loc", "", ns)) for l in raiz.findall("s:sitemap", ns)]
        for _, loc in sorted(hijos, reverse=True)[:3]:
            try:
                sub = ET.fromstring(_get(loc, timeout=20).content)
                fechas += [x.text[:10] for x in sub.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}lastmod") if x.text]
            except Exception:
                continue
        fechas = [f for f in fechas if re.match(r"\d{4}-\d\d-\d\d", f) and f <= hoy().isoformat()]
        if fechas:
            return max(fechas)
    return None


def revisar_sitio(dominio: str, limite: str) -> dict:
    """Responde, título, redes enlazadas, feed y última publicación."""
    res = {"dominio": dominio}
    base = None
    for pref in ("https://", "https://www.", "http://"):
        try:
            r = _get(pref + dominio, timeout=25, allow_redirects=True)
            if r.status_code < 400:
                base = f"{urllib.parse.urlparse(r.url).scheme}://{urllib.parse.urlparse(r.url).netloc}"
                camino = urllib.parse.urlparse(pref + dominio).path.rstrip("/")
                texto = r.text[:600000]
                break
            res["error"] = f"HTTP {r.status_code}"
        except requests.RequestException as exc:
            res["error"] = type(exc).__name__
    if not base:
        return res
    res.pop("error", None)
    res["responde"] = True
    res["final"] = r.url
    m = re.search(r"<title[^>]*>(.*?)</title>", texto, re.S | re.I)
    res["titulo"] = html.unescape(re.sub(r"\s+", " ", m.group(1))).strip()[:150] if m else ""
    og = re.search(r'property="og:site_name"\s+content="([^"]+)"', texto) or re.search(r'content="([^"]+)"\s+property="og:site_name"', texto)
    res["site_name"] = html.unescape(og.group(1)) if og else ""
    res["ig_enlazados"] = sorted({h for h in re.findall(r"instagram\.com/([A-Za-z0-9_.]{2,30})", texto) if h.lower() not in IG_NO})[:5]
    yts = re.findall(r"youtube\.com/(@[\w.-]{2,40}|channel/UC[\w-]{22}|c/[\w.-]+|user/[\w.-]+)", texto)
    res["yt_enlazados"] = sorted(set(yts))[:3]
    feeds = re.findall(r'<link[^>]+type="application/(?:rss|atom)\+xml"[^>]*>', texto, re.I)
    feed_urls = []
    for f in feeds:
        h = re.search(r'href="([^"]+)"', f)
        if h and "comments" not in h.group(1):
            feed_urls.append(urllib.parse.urljoin(base + "/", html.unescape(h.group(1))))
    feed_urls += [base + camino + p for p in ("/feed/", "/rss", "/feed")]
    ultima = None
    for fu in dict.fromkeys(feed_urls):
        try:
            fechas = _fechas_feed(fu)
        except Exception:
            continue
        if fechas:
            ultima = max(fechas)
            res["rss"] = fu
            res["fecha_por"] = "feed"
            break
    if not ultima or ultima < limite:
        sm = _sitemap_ultima(base)
        if sm and (not ultima or sm > ultima):
            ultima, res["fecha_por"] = sm, "sitemap"
    res["ultima"] = ultima
    return res


def gn_ultima(dominio: str, dias: int) -> str | None:
    with _gn_lock:
        try:
            items = google_noticias(dominio, dias)
        except Exception:
            items = []
        time.sleep(1.2)
    return max((i["fecha"] for i in items), default=None)


def revisar_ig(handle: str) -> dict:
    from .instagram import Graph, limpiar
    if _estado["ig_limite"]:
        return {"handle": handle, "error": "límite de la API alcanzado; no revisado"}
    with _ig_lock:
        time.sleep(IG_PAUSA)
        _estado["ig_llamadas"] += 1
        try:
            g = Graph()
            d = g.get(g.yo, fields=f"business_discovery.username({handle}){{username,name,followers_count,media_count,"
                                   f"media.limit(5){{timestamp}}}}")["business_discovery"]
        except Exception as exc:
            msg = limpiar(exc)
            if re.match(r"(4|17|32|613|80002):", msg) or "limit" in msg.lower():
                log.warning("Instagram: límite de la API (%s). Pausa de 20 minutos y reintento.", msg[:80])
                time.sleep(1200)
                try:
                    d = g.get(g.yo, fields=f"business_discovery.username({handle}){{username,name,followers_count,media_count,"
                                           f"media.limit(5){{timestamp}}}}")["business_discovery"]
                except Exception as exc2:
                    msg = limpiar(exc2)
                    if re.match(r"(4|17|32|613|80002):", msg):
                        _estado["ig_limite"] = True
                    return {"handle": handle, "error": msg[:100]}
            else:
                return {"handle": handle, "error": msg[:100]}
    fechas = [m["timestamp"][:10] for m in (d.get("media") or {}).get("data", [])]
    return {"handle": d.get("username", handle), "nombre": d.get("name", ""), "seguidores": d.get("followers_count"),
            "publicaciones": d.get("media_count"), "ultima": max(fechas, default=None)}


def revisar_yt(ref: str) -> dict:
    try:
        if ref.startswith("UC"):
            cid = ref
        elif ref.startswith("channel/"):
            cid = ref.split("/", 1)[1]
        else:
            ruta = ref if ref.startswith(("@", "c/", "user/")) else "@" + ref
            r = _get(f"https://www.youtube.com/{urllib.parse.quote(ruta)}", cookies={"CONSENT": "YES+1"}, timeout=25)
            m = re.search(r'"(?:channelId|externalId)":"(UC[\w-]{22})"', r.text) or re.search(r"channel/(UC[\w-]{22})", r.text)
            if not m:
                return {"ref": ref, "error": "canal no encontrado"}
            cid = m.group(1)
        feed = _feed(URL_YT.format(cid=cid))
        fechas = [_fecha(e) for e in feed.entries]
        return {"ref": ref, "cid": cid, "titulo": feed.feed.get("title", ""), "ultima": max(fechas, default=None)}
    except Exception as exc:
        return {"ref": ref, "error": type(exc).__name__}


# ---------------- una fuente ----------------

def procesar(item: dict, dias: int) -> dict:
    limite = (hoy() - dt.timedelta(days=dias)).isoformat()
    nombre = item["nombre"]
    out = {k: item.get(k) for k in ("id", "nicho", "nombre", "accion")}
    notas = []

    # candidatos de sitio
    webs = []
    if item.get("dominio"):
        webs.append(("planilla", item["dominio"]))
    wd = []
    if item.get("buscar_web") or item.get("buscar_ig"):
        wd = [w for w in wikidata(nombre) if w["chile"] and w["parecido"] >= 0.5]
        out["wikidata"] = [{k: w[k] for k in ("qid", "label", "desc")} for w in wd[:2]]
        for w in wd[:2]:
            webs += [("wikidata", dominio_de(u) + urllib.parse.urlparse(u if "//" in u else "https://" + u).path.rstrip("/")) for u in w["web"]]
    sitio = None
    vistos = set()
    for origen, dom in webs:
        dom = dom.strip().rstrip("/")
        if not dom or dom in vistos:
            continue
        vistos.add(dom)
        s = revisar_sitio(dom, limite)
        s["origen"] = origen
        if s.get("responde"):
            s["parecido"] = parecido(nombre, s.get("titulo", ""), s.get("site_name", ""), dom)
            if origen == "planilla" or s["parecido"] >= 0.5:
                sitio = s
                break
        notas.append(f"sitio {dom} ({origen}): {s.get('error') or 'no coincide el nombre: ' + s.get('titulo', '')[:60]}")
    if not sitio and item.get("buscar_web"):
        for u in buscar(f"{nombre} Chile")[:8]:
            dom = dominio_de(u)
            if not dom or any(x in dom for x in SOCIALES) or dom in vistos:
                continue
            vistos.add(dom)
            s = revisar_sitio(dom, limite)
            s["origen"] = "buscador"
            if s.get("responde"):
                s["parecido"] = parecido(nombre, s.get("titulo", ""), s.get("site_name", ""), dom)
                if s["parecido"] >= 0.5:
                    sitio = s
                    break
            if len(vistos) >= 5:
                break
    if sitio:
        if (sitio.get("ultima") or "") < limite:
            g = gn_ultima(sitio["dominio"], dias)
            if g and g > (sitio.get("ultima") or ""):
                sitio["ultima"], sitio["fecha_por"] = g, "google_noticias"
        out["web"] = sitio
    out["notas"] = notas

    # Instagram
    igs = []
    if item.get("instagram"):
        igs.append(("planilla", item["instagram"]))
    for w in wd[:2]:
        igs += [("wikidata", h) for h in w["ig"]]
    if sitio:
        igs += [("sitio", h) for h in sitio.get("ig_enlazados", [])]
    ig = None
    probados = set()
    for origen, h in igs:
        h = h.strip().lstrip("@").rstrip("/")
        if h.lower() in probados or len(probados) >= 3:
            continue
        probados.add(h.lower())
        r = revisar_ig(h)
        r["origen"] = origen
        if not r.get("error"):
            r["parecido"] = parecido(nombre, r.get("nombre", ""), r["handle"])
            if origen in ("wikidata", "sitio") or r["parecido"] >= 0.5:
                ig = r
                break
        out.setdefault("ig_descartados", []).append(r)
    if not ig and item.get("buscar_ig"):
        for u in buscar(f"{nombre} instagram")[:10]:
            m = re.search(r"instagram\.com/([A-Za-z0-9_.]{2,30})", u)
            if not m or m.group(1).lower() in IG_NO or m.group(1).lower() in probados:
                continue
            if parecido(nombre, m.group(1)) < 0.5:  # el usuario debe parecerse al nombre: ahorra llamadas a la API
                continue
            probados.add(m.group(1).lower())
            r = revisar_ig(m.group(1))
            r["origen"] = "buscador"
            if not r.get("error"):
                r["parecido"] = parecido(nombre, r.get("nombre", ""), r["handle"])
                if r["parecido"] >= 0.5:
                    ig = r
                    break
            out.setdefault("ig_descartados", []).append(r)
            if len(probados) >= 3:
                break
    if ig:
        out["instagram"] = ig

    # YouTube
    yts = []
    if item.get("youtube"):
        yts.append(item["youtube"])
    for w in wd[:2]:
        yts += w["yt"]
    if sitio:
        yts += sitio.get("yt_enlazados", [])
    for ref in list(dict.fromkeys(yts))[:2]:
        r = revisar_yt(ref)
        if not r.get("error"):
            out["youtube"] = r
            break
    # Sin canal conocido: buscar «nombre youtube» en los buscadores y probar los canales que aparezcan.
    # Solo se acepta un canal cuyo título se parezca al nombre buscado.
    if not out.get("youtube") and item.get("buscar_yt"):
        probados_yt = set(yts)
        for u in buscar(f"{nombre} youtube")[:12]:
            m = re.search(r"youtube\.com/(@[\w.-]{2,40}|channel/UC[\w-]{22}|c/[\w.-]+|user/[\w.-]+)", u)
            if not m or m.group(1) in probados_yt:
                continue
            probados_yt.add(m.group(1))
            r = revisar_yt(m.group(1))
            if not r.get("error"):
                r["parecido"] = parecido(nombre, r.get("titulo", ""), m.group(1).lstrip("@"))
                r["origen"] = "buscador"
                if r["parecido"] >= 0.5:
                    out["youtube"] = r
                    break
                out.setdefault("yt_descartados", []).append(r)
            if len(probados_yt) >= len(yts) + 4:
                break

    ultimas = [c.get("ultima") for c in (out.get("web"), out.get("instagram"), out.get("youtube")) if c and c.get("ultima")]
    out["ultima"] = max(ultimas, default=None)
    out["activa"] = bool(out["ultima"] and out["ultima"] >= limite)
    return out


def main() -> None:
    entrada, salida = sys.argv[1], sys.argv[2]
    dias = int(sys.argv[3]) if len(sys.argv) > 3 else 14
    items = json.load(open(entrada, encoding="utf-8"))
    log.info("Buscando %s fuentes", len(items))
    resultados = []
    hechos = [0]

    lock = threading.Lock()

    def guardar():
        json.dump({"fecha": hoy().isoformat(), "dias": dias, "estado": _estado, "completo": len(resultados) == len(items),
                   "resultados": resultados}, open(salida, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    def uno(it):
        try:
            r = procesar(it, dias)
        except Exception as exc:
            r = {"id": it.get("id"), "nombre": it.get("nombre"), "error": f"{type(exc).__name__}: {exc}"[:200]}
        with lock:
            resultados.append(r)
            hechos[0] += 1
            if hechos[0] % 20 == 0:
                log.info("%s/%s", hechos[0], len(items))
                guardar()
        return r

    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(uno, items))
    guardar()
    log.info("Listo: %s activas de %s. Estado de buscadores: %s", sum(r.get("activa", False) for r in resultados), len(resultados), _estado)


if __name__ == "__main__":
    main()
