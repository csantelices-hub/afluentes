"""Recolecta lo publicado por cada fuente de las canastas, por todos sus canales.

Por fuente, en este orden:
  - sitio web: su RSS propio si lo tiene; si no, Google Noticias filtrado por
    dominio; si Google no trae nada, el feed o el sitemap del propio sitio (sitio_propio.py).
  - YouTube: el feed público del canal (títulos y vistas).
  - Instagram: lo hace instagram.py (necesita el secreto IG_TOKEN).

Solo guarda títulos, enlaces, fechas y conteos agregados: nunca datos de personas.
Cada corrida actualiza data/estado/salud_fuentes.json, que dice qué canal de
qué fuente no está trayendo datos.
"""
from __future__ import annotations

import datetime as dt
import re
import threading
import time
import urllib.parse

import feedparser
import requests

from concurrent.futures import ThreadPoolExecutor

from .comun import (DATOS, ajustes, anexar_jsonl, es_ruido, escribir_json, espera_429, hoy, leer_json, leer_jsonl, normalizar, reescribir_jsonl, log,
                    nichos, sesion, sitios_tienda)

URL_GN = "https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={gl}:{lang}"
URL_YT = "https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
CABECERAS = {"User-Agent": "Afluentes/0.2 (observatorio de narrativas; contacto en el repositorio)"}
SALUD = DATOS / "estado" / "salud_fuentes.json"


def todas_las_fuentes():
    """Cada fuente con su nicho. Las tiendas online (sitios_tienda en ajustes) se leen sin su sitio web:
    lo que Google devuelve de ellas son fichas de productos, no noticias."""
    tiendas = sitios_tienda()
    for nid, nicho in nichos().items():
        for f in nicho.get("fuentes") or []:
            if f.get("dominio") in tiendas:
                f = {k: v for k, v in f.items() if k != "dominio"}
            yield nid, f


def fuentes_web():
    """Fuentes con sitio web (las que puede reconstruir GDELT)."""
    for nid, f in todas_las_fuentes():
        if f.get("dominio"):
            yield nid, f


def _fecha(e) -> str:
    p = e.get("published_parsed") or e.get("updated_parsed")
    return (dt.date(*p[:3]) if p else hoy()).isoformat()


class Limitado(Exception):
    """El servidor respondió 429 (demasiadas consultas) incluso después de esperar."""


def _feed(url: str, esperas_429: int = 0, rapido: bool = False) -> feedparser.FeedParserDict:
    """Descarga y lee un feed. Con esperas_429 > 0, ante un 429 espera y reintenta esas veces. `rapido`: espera
    10 s en vez de 30 y reintenta una vez en vez de tres (para los RSS propios de las fuentes)."""
    for intento in range(esperas_429 + 1):
        r = sesion(rapido).get(url, headers=CABECERAS, timeout=10 if rapido else 30)
        if r.status_code != 429:
            r.raise_for_status()
            return feedparser.parse(r.content)
        if intento < esperas_429:
            pausa = espera_429(r, intento)
            log.info("429 de %s: espera de %.0f s", urllib.parse.urlparse(url).netloc, pausa)
            time.sleep(pausa)
    raise Limitado(f"429 de {urllib.parse.urlparse(url).netloc}")


TOPE_GOOGLE = 95  # Google Noticias entrega como máximo ~100 resultados por consulta


EN_TOPE: dict[str, int] = {}  # dominios que siguieron trayendo notas nuevas hasta el final: pueden venir incompletos
# Medios que llenan la consulta de Google ({dominio: {"llena": fecha, "leido": hora}}). Se anotan solos en la corrida
# diaria y se leen además en cada tanda del día (leer_grandes): la consulta de las últimas 6 horas trajo el 96 % de lo
# publicado en ese lapso; la de 2 días, un tercio (Radio Bío-Bío: 76 de 233 notas; ensayo con Google real, 31-dic-2026).
GRANDES: dict[str, dict] = {}
RUTA_GRANDES = DATOS / "estado" / "medios_grandes.json"
# Palabras que no separan nada: Google busca en toda la página, y estas están en casi todas.
_COMUNES = set("para tras chile como esta este estos estas desde sobre entre hasta anos dias region gobierno presidente kast "
               "tiene mas pero sera cuando donde quien todo todos ante bajo cada segun tambien luego mientras noticias".split())


def _cfg_grandes() -> dict:
    return {"palabras_max": 16, "nichos_fuera": ["futbol", "farandula"]} | (ajustes().get("medios_grandes") or {})


def _google_por_palabras(consulta: str, items: list[dict]) -> tuple[list[dict], bool]:
    """Completa una consulta llena repitiéndola con las palabras más frecuentes de los titulares ya hallados. Para cuando
    tres seguidas casi no traen nada nuevo. Devuelve (publicaciones, si paró por el máximo y no por agotarse)."""
    vistos = {i["titulo"] for i in items}
    items, usadas, flojas = list(items), set(), 0
    maximo = _cfg_grandes()["palabras_max"]
    for _ in range(maximo):
        cuenta: dict[str, int] = {}
        for t in vistos:
            for p in set(re.findall(r"[a-záéíóúñ]{4,}", t.lower())):
                if normalizar(p) not in _COMUNES and p not in usadas:
                    cuenta[p] = cuenta.get(p, 0) + 1
        if not cuenta:
            return items, False
        palabra = min(cuenta, key=lambda p: (-cuenta[p], p))
        usadas.add(palabra)
        time.sleep(1)
        nuevas = [i for i in _google_consulta(f'{consulta} "{palabra}"') if i["titulo"] not in vistos]
        items += nuevas
        vistos |= {i["titulo"] for i in nuevas}
        flojas = flojas + 1 if len(nuevas) < 3 else 0
        if flojas >= 3:
            return items, False
    return items, maximo > 0


def _horas_desde(dominio: str) -> float | None:
    leido = (GRANDES.get(dominio) or {}).get("leido")
    if not leido:
        return None
    return (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(leido)).total_seconds() / 3600


def _leer_ventana(dominio: str, horas: float) -> list[dict]:
    """Lo publicado desde la última lectura, con dos horas de traslape (Google tarda en mostrar algunas notas)."""
    consulta = f"site:{dominio} when:{max(4, int(horas) + 3)}h"
    items = _google_consulta(consulta)
    if len(items) >= TOPE_GOOGLE:
        items, falta = _google_por_palabras(consulta, items)
        if falta:
            EN_TOPE[dominio] = len(items)
    return items


def _anotar_leido(dominio: str) -> None:
    GRANDES.setdefault(dominio, {})["leido"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")


def google_noticias(dominio: str, dias: int = 2) -> list[dict]:
    """Lo publicado por un dominio. Si la consulta llega al tope de Google, el medio queda anotado como grande y se
    completa: con lo publicado desde la última tanda si fue hace menos de 12 horas, y si no, palabra por palabra.
    Nunca devuelve menos que la primera consulta."""
    consulta = f"site:{dominio} when:{dias}d"
    salida = _google_consulta(consulta)
    if len(salida) < TOPE_GOOGLE:
        return salida
    time.sleep(1)
    if _nicho_de(dominio) in _cfg_grandes()["nichos_fuera"]:  # el fútbol y la farándula no entran al tablero: como antes
        for i in range(dias):
            dia = hoy() - dt.timedelta(days=i)
            salida = salida + _google_consulta(f"site:{dominio} after:{(dia - dt.timedelta(days=1)).isoformat()} "
                                               f"before:{(dia + dt.timedelta(days=1)).isoformat()}")
            time.sleep(1)
    else:
        horas = _horas_desde(dominio)
        if horas is not None and horas <= 12:
            salida = salida + _leer_ventana(dominio, horas)
        else:
            salida, falta = _google_por_palabras(consulta, salida)
            if falta:
                EN_TOPE[dominio] = len(salida)
        GRANDES.setdefault(dominio, {})["llena"] = hoy().isoformat()
        _anotar_leido(dominio)
    vistos, juntos = set(), []
    for it in salida:
        if it["titulo"] not in vistos:
            vistos.add(it["titulo"])
            juntos.append(it)
    return juntos


def _nicho_de(dominio: str) -> str | None:
    return next((nid for nid, f in fuentes_web() if f.get("dominio") == dominio), None)


def leer_grandes() -> int:
    """Tanda entre corridas diarias (acción «Instagram»): lo que los medios grandes publicaron desde la última lectura.
    Devuelve cuántas publicaciones eran nuevas."""
    GRANDES.clear()
    GRANDES.update(leer_json(RUTA_GRANDES, {}))
    limite = (hoy() - dt.timedelta(days=14)).isoformat()
    todo, fallas, leidos = [], 0, 0
    fuera = _cfg_grandes()["nichos_fuera"]
    for nid, f in fuentes_web():
        g = GRANDES.get(f.get("dominio") or "")
        if not g or g.get("llena", "") < limite or nid in fuera:
            continue
        try:
            horas = _horas_desde(f["dominio"])
            items = _leer_ventana(f["dominio"], min(24, horas if horas is not None else 24))
            todo += con_fuente(utiles(items, f, "google"), nid, f, "google")
            _anotar_leido(f["dominio"])
            leidos, fallas = leidos + 1, 0
        except Exception as exc:
            log.warning("Medios grandes, %s: %s", f["nombre"], exc)
            fallas += 1
            if fallas >= 3:  # Google está bloqueando: lo que falte lo trae la próxima tanda, que mira desde la última lectura
                break
        time.sleep(1.5)
    nuevas = guardar(todo)
    guardar_descartados()
    escribir_json(RUTA_GRANDES, GRANDES)
    log.info("Medios grandes: %s leídos, %s publicaciones nuevas%s", leidos, nuevas, f" · incompletos: {sorted(EN_TOPE)}" if EN_TOPE else "")
    return nuevas


def _google_consulta(consulta: str) -> list[dict]:
    cfg = ajustes()
    q = urllib.parse.quote(consulta)
    feed = _feed(URL_GN.format(q=q, hl=cfg["idioma"], gl=cfg["pais"], lang=cfg["idioma"].split("-")[0]), esperas_429=2)
    salida = []
    for e in feed.entries:
        titulo = e.get("title", "").strip()
        fuente_rss = (e.get("source") or {}).get("title", "")
        if fuente_rss and titulo.endswith(" - " + fuente_rss):
            titulo = titulo[: -len(" - " + fuente_rss)]
        if titulo:
            salida.append({"titulo": titulo, "enlace": e.get("link", ""), "fecha": _fecha(e)})
    return salida


def _dominio_de(url: str) -> str:
    host = urllib.parse.urlparse(url or "").netloc.lower()
    return host[4:] if host.startswith("www.") else host


def google_lote(dominios: list[str], dias: int = 2, dividir: bool = True) -> dict[str, list[dict]]:
    """Una consulta para varios dominios. Si viene llena (Google corta en ~100), se consulta uno por uno (salvo con
    dividir=False: para saber solo la fecha más reciente basta con la primera consulta)."""
    cfg = ajustes()
    q = urllib.parse.quote("(" + " OR ".join(f"site:{d}" for d in dominios) + f") when:{dias}d")
    feed = _feed(URL_GN.format(q=q, hl=cfg["idioma"], gl=cfg["pais"], lang=cfg["idioma"].split("-")[0]), esperas_429=2)
    if dividir and len(feed.entries) >= 90 and len(dominios) > 1:
        salida = {}
        for d in dominios:
            salida[d] = google_noticias(d, dias)
            time.sleep(1)
        return salida
    salida = {d: [] for d in dominios}
    for e in feed.entries:
        fuente = e.get("source") or {}
        host = _dominio_de(fuente.get("href", ""))
        destino = next((d for d in dominios if host == d or host.endswith("." + d)), None)
        if not destino:
            continue
        titulo = e.get("title", "").strip()
        if fuente.get("title") and titulo.endswith(" - " + fuente["title"]):
            titulo = titulo[: -len(" - " + fuente["title"])]
        if titulo:
            salida[destino].append({"titulo": titulo, "enlace": e.get("link", ""), "fecha": _fecha(e)})
    return salida


def podar(dias: int) -> None:
    """Borra las publicaciones guardadas más antiguas que `dias` (el histórico usa 90)."""
    limite = (hoy() - dt.timedelta(days=dias)).isoformat()
    for ruta in (DATOS / "articulos").glob("*.jsonl"):
        if ruta.stem < limite:
            ruta.unlink()


def rss_propio(url: str, dias: int = 7) -> list[dict]:
    limite = (hoy() - dt.timedelta(days=dias)).isoformat()
    if "/wp-json/" in url:
        return wordpress(url, limite)
    return [{"titulo": e.get("title", "").strip(), "enlace": e.get("link", ""), "fecha": _fecha(e)}
            for e in _feed(url, rapido=True).entries if e.get("title") and _fecha(e) >= limite]


def wordpress(url: str, limite: str, paginas: int = 5) -> list[dict]:
    """Entradas de un sitio WordPress por su API pública (/wp-json/wp/v2/posts), para sitios sin feed RSS.
    Pide de a 100, de la más nueva a la más antigua, hasta pasar la fecha límite."""
    import html as _html
    sep = "&" if "?" in url else "?"
    salida = []
    for pagina in range(1, paginas + 1):
        r = sesion().get(f"{url}{sep}per_page=100&page={pagina}&_fields=date,title,link", headers=CABECERAS, timeout=30)
        if r.status_code == 400 and pagina > 1:  # no hay más páginas
            break
        r.raise_for_status()
        entradas = r.json()
        if not isinstance(entradas, list):
            raise ValueError("la API de WordPress no devolvió una lista")
        for e in entradas:
            fecha = (e.get("date") or "")[:10]
            titulo = re.sub(r"<[^>]+>", "", _html.unescape((e.get("title") or {}).get("rendered", ""))).strip()
            if titulo and fecha >= limite:
                salida.append({"titulo": titulo, "enlace": e.get("link", ""), "fecha": fecha})
        if len(entradas) < 100 or min((e.get("date") or "")[:10] for e in entradas) < limite:
            break
    return salida


_yt_lock = threading.Lock()


def canal_youtube(handle: str) -> str:
    """Convierte @nombre en el id del canal (UC...), con caché."""
    with _yt_lock:
        cache = leer_json(DATOS / "estado" / "youtube_ids.json", {})
    if handle in cache:
        return cache[handle]
    if re.fullmatch(r"(channel/)?UC[\w-]{22}", handle):
        return handle.split("/")[-1]
    h = handle if handle.startswith(("@", "c/", "user/")) else "@" + handle
    r = sesion().get(f"https://www.youtube.com/{urllib.parse.quote(h)}", headers=CABECERAS | {"Accept-Language": "es-CL"},
                     cookies={"CONSENT": "YES+1"}, timeout=30)
    r.raise_for_status()
    m = re.search(r'"(?:channelId|externalId)":"(UC[\w-]{22})"', r.text) or re.search(r"channel/(UC[\w-]{22})", r.text)
    if not m:
        raise ValueError("no se encontró el canal")
    with _yt_lock:
        cache = leer_json(DATOS / "estado" / "youtube_ids.json", {})
        cache[handle] = m.group(1)
        escribir_json(DATOS / "estado" / "youtube_ids.json", cache)
    return m.group(1)


def youtube(handle: str, dias: int = 7) -> list[dict]:
    """Últimos videos del canal. El feed de YouTube a veces responde 503 o 404 a las IP de GitHub:
    se reintenta con pausa y, si sigue fallando, se prueba el feed de la lista «subidas» (UU...) del canal."""
    limite = (hoy() - dt.timedelta(days=dias)).isoformat()
    cid = canal_youtube(handle)
    urls = [URL_YT.format(cid=cid), "https://www.youtube.com/feeds/videos.xml?playlist_id=UU" + cid[2:]]
    feed, ultimo_error = None, None
    for url in urls:
        for pausa in (0, 4, 10):
            time.sleep(pausa)
            try:
                feed = _feed(url)
                break
            except requests.HTTPError as exc:
                ultimo_error = exc
                if exc.response is not None and exc.response.status_code not in (404, 429, 500, 502, 503):
                    raise
        if feed is not None:
            break
    if feed is None:
        raise ultimo_error
    salida = []
    for e in feed.entries:
        if _fecha(e) < limite:
            continue
        vistas = (e.get("media_statistics") or {}).get("views")
        salida.append({"titulo": e.get("title", "").strip(), "enlace": e.get("link", ""), "fecha": _fecha(e),
                       "vistas": int(vistas) if vistas and str(vistas).isdigit() else None})
    return salida


def _clave_titulo(a: dict) -> tuple:
    return (a.get("fuente"), normalizar(a.get("titulo") or "")[:120])


ANTIGUEDAD_MAXIMA = 8


def guardar(items: list[dict]) -> int:
    """Anexa por fecha de publicación, sin repetir enlaces ni el mismo titular de la misma fuente en 3 días
    (Google cambia el enlace de una misma nota). Si una publicación de YouTube o Instagram ya estaba,
    actualiza sus vistas e interacciones. Devuelve cuántas eran nuevas."""
    por_dia: dict[str, list[dict]] = {}
    manana = (hoy() + dt.timedelta(days=1)).isoformat()
    # Ninguna vía mira más de 7 días atrás: lo que llega más antiguo viene mal fechado (Google Noticias devolvió en
    # dic-2026 una nota de 2024 como reciente) y, guardado en su día, cambiaba las cifras de semanas ya cerradas.
    # Instagram queda fuera: cada cuenta se lee cuando le toca y trae legítimamente hasta 10 días atrás.
    viejo = (hoy() - dt.timedelta(days=ANTIGUEDAD_MAXIMA)).isoformat()
    descartadas = 0
    for it in items:
        if it["fecha"] > manana:  # feeds mal fechados (a veces traen años futuros)
            it["fecha"] = hoy().isoformat()
        if it["fecha"] < viejo and it.get("canal") != "instagram":
            descartadas += 1
            continue
        por_dia.setdefault(it["fecha"], []).append(it)
    if descartadas:
        log.info("Publicaciones con fecha de más de %s días: %s, no se guardan", ANTIGUEDAD_MAXIMA, descartadas)
    nuevos = 0
    for dia in list(por_dia):
        por_dia[dia] = [it for it in por_dia[dia] if not es_ruido(it)]
    for dia, filas in sorted(por_dia.items()):
        ruta = DATOS / "articulos" / f"{dia}.jsonl"
        actuales = leer_jsonl(ruta)
        por_enlace = {a.get("enlace"): a for a in actuales if a.get("enlace")}
        d0 = dt.date.fromisoformat(dia)
        titulos = {_clave_titulo(a) for a in actuales}
        for k in (1, 2):
            titulos |= {_clave_titulo(a) for a in leer_jsonl(DATOS / "articulos" / f"{(d0 - dt.timedelta(days=k)).isoformat()}.jsonl")}
        nuevas, cambio = [], False
        for f in filas:
            if not f.get("enlace"):
                continue
            previa = por_enlace.get(f["enlace"])
            if previa is not None:
                for campo in ("vistas", "interacciones"):
                    if (f.get(campo) or 0) > (previa.get(campo) or 0):
                        previa[campo] = f[campo]
                        cambio = True
                continue
            clave = _clave_titulo(f)
            if clave in titulos:
                continue
            titulos.add(clave)
            por_enlace[f["enlace"]] = f
            nuevas.append(f)
        if cambio:
            reescribir_jsonl(ruta, actuales + nuevas)
        else:
            anexar_jsonl(ruta, nuevas)
        nuevos += len(nuevas)
    return nuevos


# Lo que el filtro de ruido descarta en cada recolección, por motivo, con algunos ejemplos de medios (no de Instagram,
# que es contenido de cuentas que se guarda cifrado). Antes no quedaba rastro: así se perdían noticias reales con fecha
# al final del titular sin que nadie lo notara (28-dic-2026).
DESCARTES: dict[str, int] = {}
EJEMPLOS_DESCARTE: dict[str, list[str]] = {}
# Todo lo descartado de medios (no de Instagram), para revisar el filtro con dos semanas de datos (Cata, 28-dic-2026):
# se guarda en data/descartes/AAAA-MM-DD.jsonl y se borra a los 14 días.
DESCARTADOS: list[dict] = []
DIAS_DESCARTES = 14
_candado_descartes = threading.Lock()


def guardar_descartados() -> None:
    """Anexa lo descartado hoy (sin repetir) y borra los archivos de más de DIAS_DESCARTES días."""
    carpeta = DATOS / "descartes"
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{hoy().isoformat()}.jsonl"
    vistos = {(x.get("fuente"), x.get("titulo")) for x in leer_jsonl(ruta)} if ruta.exists() else set()
    nuevos = [x for x in DESCARTADOS if (x["fuente"], x["titulo"]) not in vistos]
    if nuevos:
        anexar_jsonl(ruta, nuevos)
    limite = (hoy() - dt.timedelta(days=DIAS_DESCARTES)).isoformat()
    for viejo in carpeta.glob("*.jsonl"):
        if viejo.stem < limite:
            viejo.unlink()


def utiles(items: list[dict], f: dict, canal: str) -> list[dict]:
    """Solo lo que pasa el filtro de ruido: una fuente que trae puras páginas sin noticia cuenta como vacía."""
    salida = []
    for it in items:
        motivo = es_ruido(it | {"canal": canal, "fuente": f["nombre"], "dominio": f.get("dominio")})
        if not motivo:
            salida.append(it)
            continue
        with _candado_descartes:
            DESCARTES[motivo] = DESCARTES.get(motivo, 0) + 1
            ej = EJEMPLOS_DESCARTE.setdefault(motivo, [])
            if canal != "instagram":
                if len(ej) < 15:
                    ej.append(f"{f['nombre']}: {(it.get('titulo') or '')[:120]}")
                DESCARTADOS.append({"fuente": f["nombre"], "canal": canal, "motivo": motivo,
                                    "titulo": (it.get("titulo") or "")[:200], "enlace": it.get("enlace")})
    return salida


def con_fuente(items: list[dict], nid: str, f: dict, canal: str) -> list[dict]:
    for it in items:
        it.update({"fuente": f["nombre"], "nicho": nid, "secundario": f.get("secundario"), "region": f.get("region"),
                   "dominio": f.get("dominio"), "canal": canal})
    return items


def silencio_raro(promedio: float | None) -> bool:
    """Que una fuente no traiga nada es raro solo si normalmente trae algo (1 o más por recolección)."""
    return bool(promedio and promedio >= 1)


def anotar_salud(salud: dict, f: dict, nid: str, canal: str, n: int | None, error: str | None = None) -> None:
    s = salud.setdefault(f["nombre"], {"nicho": nid, "canales": {}})
    s["nicho"] = nid
    c = s["canales"].setdefault(canal, {})
    c["revisado"] = hoy().isoformat()
    c["ultimo_conteo"] = n or 0
    c["error"] = error
    if n:
        c["ultimo_dato"] = hoy().isoformat()
    # Promedio móvil de lo que trae el canal: si una fuente que traía bastante cae de golpe, algo se rompió.
    prom = c.get("promedio")
    if not error:
        c["caida"] = bool(prom and prom >= 5 and (n or 0) < 0.3 * prom)
        c["promedio"] = round((n or 0) if prom is None else 0.8 * prom + 0.2 * (n or 0), 1)


HILOS = 8  # feeds de sitios distintos: se pueden pedir a la vez sin arriesgar bloqueos


def _en_paralelo(fn, tareas: list, hilos: int | None = None) -> list:
    """Aplica fn a cada tarea con varios hilos; devuelve (resultado, error) en el mismo orden."""
    def uno(t):
        try:
            return fn(t), None
        except Exception as exc:
            return None, f"{type(exc).__name__}: {exc}"[:200]
    with ThreadPoolExecutor(max_workers=hilos or HILOS) as ex:
        return list(ex.map(uno, tareas))


INTENTOS = DATOS / "estado" / "web_intentos.json"
RSS_FALLAS_PARA_SALTAR = 3   # días seguidos con el RSS fallando: desde ahí se va directo a Google Noticias
GOOGLE_VACIO_PARA_SALTAR = 14  # días seguidos sin nada en Google Noticias: desde ahí se le consulta una vez por semana
REPROBAR_DIAS = 7


def _toca(registro: dict, fallas: str, umbral: int, probado: str) -> bool:
    """Si hoy se consulta esta vía: siempre, salvo que lleve `umbral` días seguidos sin servir; entonces, una vez por
    semana (para darse cuenta si vuelve a funcionar)."""
    if registro.get(fallas, 0) < umbral:
        return True
    ultimo = registro.get(probado)
    return not ultimo or ultimo <= (hoy() - dt.timedelta(days=REPROBAR_DIAS)).isoformat()


def recolectar(dias: int = 2) -> dict:
    cfg = ajustes()
    salud = leer_json(SALUD, {})
    # Qué vías no están sirviendo (RSS que no responde, Google que nunca trae nada): ver _toca.
    intentos = leer_json(INTENTOS, {})
    todo, caidas = [], []
    fuentes = list(todas_las_fuentes())
    t0 = time.time()

    # 1. RSS propios, en paralelo. Los que fallan hace 3 días o más se prueban una vez por semana; mientras tanto la
    #    fuente se lee por Google Noticias (antes se esperaban 30 s, cuatro veces, a cada sitio caído: 4 min al día).
    resultados: dict[str, tuple[list[dict], str, str | None]] = {}
    con_rss = [(nid, f) for nid, f in fuentes if f.get("rss")]
    probar = [(nid, f) for nid, f in con_rss
              if _toca(intentos.get(f["nombre"], {}), "rss_fallas", RSS_FALLAS_PARA_SALTAR, "rss_probado")]
    for (nid, f), (items, error) in zip(probar, _en_paralelo(lambda x: rss_propio(x[1]["rss"], max(dias, 7)), probar)):
        resultados[f["nombre"]] = (utiles(items or [], f, "rss"), "rss", error)
        r = intentos.setdefault(f["nombre"], {})
        r["rss_fallas"] = r.get("rss_fallas", 0) + 1 if error else 0
        r["rss_probado"] = hoy().isoformat()
    log.info("RSS: %s feeds en %.0f s (%s que no responden hace días, por Google Noticias)", len(probar),
             time.time() - t0, len(con_rss) - len(probar))

    EN_TOPE.clear()
    GRANDES.clear()
    GRANDES.update(leer_json(RUTA_GRANDES, {}))
    # 2. Google Noticias en lotes, de a uno (un solo servidor: en paralelo nos bloquea).
    #    Si responde 429, _feed espera y reintenta; además se alarga la pausa entre consultas.
    t1 = time.time()
    pendientes = [(nid, f) for nid, f in fuentes if f.get("dominio") and not resultados.get(f["nombre"], ([],))[0]]
    # Las que Google nunca encuentra (14 días seguidos sin nada) se consultan una vez por semana: el resto de los días
    # van directo a su sitio (paso 3). Así hay menos consultas y Google pide menos pausas.
    sin_google = {f["nombre"] for _, f in pendientes
                  if not _toca(intentos.get(f["nombre"], {}), "google_vacio", GOOGLE_VACIO_PARA_SALTAR, "google_probado")}
    pendientes = [x for x in pendientes if x[1]["nombre"] not in sin_google]
    simples = [x for x in pendientes if "/" not in x[1]["dominio"]]
    con_ruta = [x for x in pendientes if "/" in x[1]["dominio"]]
    n = cfg.get("google_por_consulta", 6)
    pausa = 1.5
    lotes = [simples[i:i + n] for i in range(0, len(simples), n)] + [[x] for x in con_ruta]
    seguidos = 0  # consultas fallidas seguidas: si Google bloquea la IP, no tiene sentido seguir esperando
    google_caido = False
    for k, lote in enumerate(lotes):
        if google_caido:
            for _, f in lote:
                resultados[f["nombre"]] = ([], "google", "Google Noticias no respondió en esta corrida")
            continue
        try:
            if len(lote) == 1 and "/" in lote[0][1]["dominio"]:
                por_dom = {lote[0][1]["dominio"]: google_noticias(lote[0][1]["dominio"], dias)}
            else:
                por_dom = google_lote([f["dominio"] for _, f in lote], dias)
            for _, f in lote:
                resultados[f["nombre"]] = (utiles(por_dom.get(f["dominio"], []), f, "google"), "google", None)
                r = intentos.setdefault(f["nombre"], {})
                r["google_vacio"] = 0 if resultados[f["nombre"]][0] else r.get("google_vacio", 0) + 1
                r["google_probado"] = hoy().isoformat()
            pausa = max(1.5, pausa * 0.8)
            seguidos = 0
        except Exception as exc:
            if isinstance(exc, Limitado):
                pausa = min(pausa * 2, 15)
            log.warning("Google Noticias (lote %s): %s", k, exc)
            for _, f in lote:
                resultados[f["nombre"]] = ([], "google", str(exc)[:200])
            seguidos += 1
            if seguidos >= 4:
                google_caido = True
                log.warning("Google Noticias falló %s veces seguidas: no se consulta más en esta corrida "
                            "(se pasa directo al feed o sitemap de cada sitio).", seguidos)
        time.sleep(pausa)
    log.info("Google Noticias: %s consultas en %.0f s (%s fuentes que Google no encuentra, solo por su sitio hoy)",
             len(lotes), time.time() - t1, len(sin_google))
    for nombre in sin_google:  # como si Google no hubiera traído nada (lo de siempre para ellas): su sitio, paso 3
        resultados.setdefault(nombre, ([], "google", None))
    escribir_json(INTENTOS, intentos)
    escribir_json(RUTA_GRANDES, GRANDES)
    fallidas = sum(1 for v in resultados.values() if v[1] == "google" and v[2])
    total_google = sum(1 for v in resultados.values() if v[1] == "google")

    # 3. Respaldo: leer el propio sitio (su feed o su sitemap) de las que Google no trajo. En paralelo:
    #    son sitios distintos. Lo encontrado en cada sitio se recuerda en estado/sitios_propios.json.
    t2 = time.time()
    from . import sitio_propio
    memoria = leer_json(DATOS / "estado" / "sitios_propios.json", {})
    sitio_propio.reiniciar_cupo()
    vacias = [(nid, f) for nid, f in fuentes if f.get("dominio") and not f.get("rss")
              and not resultados.get(f["nombre"], ([],))[0]]
    for (nid, f), (res, error) in zip(vacias, _en_paralelo(
            lambda x: sitio_propio.leer(x[1]["dominio"], dias, memoria.get(x[1]["dominio"])), vacias)):
        if res is None:
            continue
        items, memoria[f["dominio"]] = res
        items = utiles(items, f, "sitio")
        if items:
            resultados[f["nombre"]] = (items, "sitio", None)
    # 3b. Medios donde la prueba de los lunes encontró que llega menos del 60 % de lo que publican y que tienen feed
    #     conocido: se lee también su feed, además de Google (antes el feed solo se usaba si Google no traía nada:
    #     PrensaFútbol llegaba al 20 % teniendo feed). Lo repetido no se guarda dos veces.
    bajas = {m["fuente"] for m in (leer_json(DATOS / "estado" / "cobertura.json", {}).get("medios") or [])
             if (m.get("pct") or 100) < 60}
    # Si la prueba encontró el feed pero no quedó guardado (pasó con Diario Concepción: 0 % el 28-dic-2026, con feed),
    # se busca acá y se recuerda. Los que siguen sin feed quedan en el aviso de cobertura del tablero.
    for nid, f in fuentes:
        if (f["nombre"] in bajas and f.get("dominio") and not f.get("rss")
                and not (memoria.get(f["dominio"]) or {}).get("feed")):
            try:
                hallado = sitio_propio.descubrir(f["dominio"]).get("feed")
            except Exception as exc:
                log.warning("Feed de %s (cobertura baja) no se pudo buscar: %s", f["nombre"], exc)
                hallado = None
            if hallado:
                memoria[f["dominio"]] = (memoria.get(f["dominio"]) or {}) | {"feed": hallado, "buscado": hoy().isoformat()}
                log.info("Feed de %s (cobertura baja) encontrado y guardado: %s", f["nombre"], hallado)
            else:
                log.warning("%s tiene cobertura baja y no se le encontró feed", f["nombre"])
    refuerzo = [(nid, f) for nid, f in fuentes if f["nombre"] in bajas and f.get("dominio") and not f.get("rss")
                and (memoria.get(f["dominio"]) or {}).get("feed")
                and (resultados.get(f["nombre"]) or ([], "", None))[1] != "sitio"]
    limite_feed = (hoy() - dt.timedelta(days=max(dias, 2))).isoformat()

    def leer_refuerzo(x):
        feed = memoria[x[1]["dominio"]]["feed"]
        return wordpress(feed, limite_feed) if "/wp-json/" in feed else sitio_propio._leer_feed(feed, limite_feed)
    sumadas = 0
    for (nid, f), (items, error) in zip(refuerzo, _en_paralelo(leer_refuerzo, refuerzo)):
        previos, via, err = resultados.get(f["nombre"]) or ([], "google", None)
        vistos = {normalizar(i["titulo"])[:60] for i in previos}
        extra = [i for i in utiles(items or [], f, "sitio") if normalizar(i["titulo"])[:60] not in vistos]
        if extra:
            resultados[f["nombre"]] = (previos + extra, via, err)
            sumadas += len(extra)
    if refuerzo:
        log.info("Feed de medios con baja cobertura: %s medios, %s titulares que Google no trajo", len(refuerzo), sumadas)
    escribir_json(DATOS / "estado" / "sitios_propios.json", memoria)
    con_algo = sum(1 for v in memoria.values() if v.get("feed") or v.get("sitemap"))
    log.info("Sitio propio: %s sitios revisados en %.0f s (%s con feed o sitemap conocido)",
             len(vacias), time.time() - t2, con_algo)

    for nid, f in fuentes:
        if f["nombre"] in resultados:
            items, via, error = resultados[f["nombre"]]
            habitual = salud.get(f["nombre"], {}).get("canales", {}).get("web", {}).get("promedio")
            anotar_salud(salud, f, nid, "web", len(items), error)
            # Un día sin titulares solo es aviso si la fuente suele traer (promedio de 1 o más por día): muchas
            # organizaciones salen en Google Noticias de vez en cuando y su silencio es lo normal, no una falla.
            if error or (not items and silencio_raro(habitual)):
                caidas.append({"fuente": f["nombre"], "nicho": nid, "canal": "web", "motivo": "error" if error else "sin titulares"})
            todo += con_fuente(items, nid, f, via)

    # 4. YouTube: de a dos a la vez (más en paralelo y YouTube responde 503). Se piden 7 días:
    # lo repetido no se guarda dos veces, y así un día con fallas no deja huecos.
    t3 = time.time()
    con_yt = [(nid, f) for nid, f in fuentes if f.get("youtube")]
    for (nid, f), (items, error) in zip(con_yt, _en_paralelo(lambda x: youtube(x[1]["youtube"], max(dias, 7)), con_yt, hilos=2)):
        if error:
            caidas.append({"fuente": f["nombre"], "nicho": nid, "canal": "youtube", "motivo": "error"})
        items = utiles(items or [], f, "youtube")
        anotar_salud(salud, f, nid, "youtube", len(items), error)
        todo += con_fuente(items or [], nid, f, "youtube")
    log.info("YouTube: %s canales en %.0f s", len(con_yt), time.time() - t3)

    nuevos = guardar(todo)
    podar(cfg.get("dias_guardados", 120))
    escribir_json(SALUD, salud)
    bruscas = sorted({n for n, x in salud.items() for c, v in x.get("canales", {}).items()
                      if v.get("caida") and v.get("revisado") == hoy().isoformat()})
    estado = {"fecha": hoy().isoformat(), "titulares": nuevos, "fuentes_sin_datos": caidas, "caidas_bruscas": bruscas,
              "google": {"consultadas": total_google, "fallidas": fallidas, "caido": google_caido,
                         "en_tope": sorted(EN_TOPE)},
              "descartes_ruido": dict(DESCARTES), "ejemplos_descarte": {k: v for k, v in EJEMPLOS_DESCARTE.items()}}
    log.info("Descartados por el filtro de ruido: %s", ", ".join(f"{k} {v}" for k, v in sorted(DESCARTES.items())) or "ninguno")
    guardar_descartados()
    escribir_json(DATOS / "estado" / "fuentes.json", estado)
    log.info("Publicaciones nuevas: %s · canales sin datos: %s · medios en %.0f s", nuevos, len(caidas), time.time() - t0)
    return estado


def cobertura(n: int = 15) -> dict:
    """Prueba semanal: para los medios que más publican, compara su propio feed (últimos 2 días) con lo que
    guardó Afluentes. Dice qué parte de lo que el medio publicó llegó de verdad."""
    from . import sitio_propio
    limite = (hoy() - dt.timedelta(days=2)).isoformat()
    guardados: dict[str, set] = {}
    conteo: dict[str, int] = {}
    for i in range(3):
        for a in leer_jsonl(DATOS / "articulos" / f"{(hoy() - dt.timedelta(days=i)).isoformat()}.jsonl"):
            if a.get("canal") in ("google", "rss", "sitio") and a.get("fecha", "") >= limite:
                guardados.setdefault(a["fuente"], set()).add(normalizar(a.get("titulo") or "")[:60])
                conteo[a["fuente"]] = conteo.get(a["fuente"], 0) + 1
    por_nombre = {f["nombre"]: f for _, f in fuentes_web()}
    memoria = leer_json(DATOS / "estado" / "sitios_propios.json", {})
    medios = []
    # Los que no se pueden medir también se anotan: antes se saltaban en silencio, y Radio Bío-Bío, el medio de noticias
    # con más publicaciones, nunca aparecía en la prueba (su feed guardado estaba detenido). 31-dic-2026.
    sin_medir: list[dict] = []
    def anotar(nombre, motivo):
        if len(sin_medir) < n:
            sin_medir.append({"fuente": nombre, "motivo": motivo, "publicaciones": conteo[nombre]})
    for nombre in sorted(conteo, key=lambda x: -conteo[x]):
        f = por_nombre.get(nombre)
        if not f or len(medios) >= n:
            continue
        try:
            feed = f.get("rss") or (memoria.get(f["dominio"]) or {}).get("feed")
            if not feed:
                feed = sitio_propio.descubrir(f["dominio"]).get("feed")
                if feed:  # antes no se guardaba y la lectura diaria nunca usaba este feed
                    memoria[f["dominio"]] = (memoria.get(f["dominio"]) or {}) | {"feed": feed, "buscado": hoy().isoformat()}
            if not feed:
                anotar(nombre, "no tiene feed conocido")
                continue
            leidos = wordpress(feed, limite) if "/wp-json/" in feed else sitio_propio._leer_feed(feed, limite)
            en_feed = [x for x in leidos if not es_ruido(x | {"canal": "rss", "fuente": nombre})]
        except Exception as exc:
            log.info("Cobertura de %s: %s", nombre, exc)
            anotar(nombre, "su feed no responde")
            continue
        if len(en_feed) < 5:
            anotar(nombre, "su feed está detenido" if not en_feed else "su feed trae muy pocas notas")
            continue
        hallados = sum(1 for x in en_feed if normalizar(x["titulo"])[:60] in guardados.get(nombre, set()))
        medios.append({"fuente": nombre, "en_feed": len(en_feed), "guardados": hallados,
                       "pct": round(100 * hallados / len(en_feed))})
    salida = {"fecha": hoy().isoformat(), "medios": medios, "sin_medir": sin_medir}
    escribir_json(DATOS / "estado" / "cobertura.json", salida)
    if sin_medir:
        log.warning("Cobertura sin medir: %s", ", ".join(f"{m['fuente']} ({m['motivo']})" for m in sin_medir))
    escribir_json(DATOS / "estado" / "sitios_propios.json", memoria)
    log.info("Cobertura: %s", ", ".join(f"{m['fuente']} {m['pct']} %" for m in medios))
    return salida


def silenciosas(dias: int = 7) -> list[dict]:
    """Canales que no traen nada hace `dias` días o más (o nunca han traído).

    Solo las fuentes y canales que siguen en la configuración: el estado guarda también las fuentes que se sacaron de
    la planilla, y el tablero llegó a listar cientos de canales que ya no se leen. En Instagram se agrega la fecha de
    la última publicación de la cuenta: si es antigua, la cuenta está inactiva (o es la equivocada) y no es una falla."""
    limite = (hoy() - dt.timedelta(days=dias)).isoformat()
    vigentes = {}
    for nid, f in todas_las_fuentes():
        canales = {c for c, campos in (("web", ("dominio", "rss")), ("instagram", ("instagram",)), ("youtube", ("youtube",)))
                   if any(f.get(k) for k in campos)}
        vigentes[f["nombre"]] = (nid, canales)
    salida = []
    for nombre, s in leer_json(SALUD, {}).items():
        if nombre not in vigentes:
            continue
        nicho, canales = vigentes[nombre]
        for canal, c in s["canales"].items():
            if canal in canales and (c.get("ultimo_dato") or "0000") < limite:
                # «error»: el canal falló en la última lectura (cuenta o sitio mal escrito, caído, bloqueado);
                # «poco»: se leyó bien pero no trajo nada, lo normal en fuentes que publican poco.
                fila = {"fuente": nombre, "nicho": nicho, "canal": canal, "tipo": "error" if c.get("error") else "poco",
                        "ultimo_dato": c.get("ultimo_dato"), "error": c.get("error")}
                ultima = (c.get("diagnostico") or {}).get("mas_reciente")
                if ultima:
                    fila["ultima_publicacion"] = ultima
                if c.get("pausa_hasta"):
                    fila["pausa_hasta"] = c["pausa_hasta"]
                salida.append(fila)
    salida.sort(key=lambda x: (x["tipo"] != "error", x["nicho"], x["fuente"]))
    return salida


if __name__ == "__main__":
    import sys
    leer_grandes() if "--grandes" in sys.argv else recolectar()
