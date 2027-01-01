"""Utilidades compartidas: rutas, lectura de configuración y archivos de datos."""
from __future__ import annotations

import copy
import datetime as dt
import functools
import json
import logging
import os
import re
import unicodedata
from pathlib import Path

import threading
import time

import requests
import yaml
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

RAIZ = Path(__file__).resolve().parent.parent
CONFIG = RAIZ / "config"
# Se pueden cambiar para pruebas (por ejemplo, con datos de ejemplo en /tmp).
DATOS = Path(os.environ.get("AFLUENTES_DATOS", RAIZ / "data"))
SITIO = Path(os.environ.get("AFLUENTES_SITIO", RAIZ / "site"))

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("afluentes")


_YAML: dict[str, tuple[float, object]] = {}


def leer_yaml(nombre: str) -> dict:
    """La configuración se lee una vez por corrida (se volvía a leer cientos de veces: 35 s de 7 min). Se devuelve
    una copia, para que nadie modifique la guardada, y se relee si el archivo cambió."""
    ruta = CONFIG / nombre
    marca = ruta.stat().st_mtime
    guardado = _YAML.get(nombre)
    if guardado is None or guardado[0] != marca:
        with open(ruta, encoding="utf-8") as f:
            guardado = _YAML[nombre] = (marca, yaml.safe_load(f))
    return copy.deepcopy(guardado[1])


def ajustes() -> dict:
    return leer_yaml("ajustes.yaml")


def nichos() -> dict:
    return leer_yaml("nichos.yaml")["nichos"]


def temas_fijos() -> list[dict]:
    return leer_yaml("temas_fijos.yaml")["temas"]


def marcos() -> list[dict]:
    return leer_yaml("marcos.yaml")["marcos"]


def correcciones() -> dict:
    """Criterios y ejemplos que el equipo le corrigió a la IA (config/correcciones_ia.yaml)."""
    try:
        c = leer_yaml("correcciones_ia.yaml") or {}
    except FileNotFoundError:
        c = {}
    return {"criterios": [str(x) for x in c.get("criterios") or []], "ejemplos": list(c.get("ejemplos") or []),
            # Criterios para el tema de agenda de cada titular (agenda.py), aparte de los de narrativas.
            "criterios_tema": [str(x) for x in c.get("criterios_tema") or []],
            # Criterios para agrupar narrativas en casos (marcos.asignar_casos).
            "criterios_caso": [str(x) for x in c.get("criterios_caso") or []],
            # Reglas para unir narrativas (marcos.unir_repetidas).
            "criterios_union": [str(x) for x in c.get("criterios_union") or []],
            # Pares de narrativas que el equipo decidió separar o juntar (marcos.unir_repetidas los respeta siempre).
            "no_unir": [p for p in c.get("no_unir") or [] if p.get("a") and p.get("b")],
            "unir": [p for p in c.get("unir") or [] if p.get("a") and p.get("b")]}


def hoy() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def escribir_json(ruta: Path, datos) -> None:
    """Escribe en un archivo temporal y lo reemplaza de una vez: si la corrida se corta a mitad,
    el archivo anterior queda intacto en vez de quedar a medio escribir."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_name(ruta.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ruta)


# ---------- red ----------
_hilo = threading.local()


def sesion(rapida: bool = False) -> requests.Session:
    """Una sesión HTTP por hilo, con conexiones reutilizadas y reintentos ante fallas pasajeras
    (cortes de conexión y errores 500/502/503/504). Los 429 (demasiadas consultas) no se reintentan
    aquí: cada recolector decide cuánto esperar. `rapida`: un solo reintento, para los feeds de sitios
    chicos (si no responden, se lee lo suyo por Google Noticias: no vale la pena esperarlos)."""
    clave = "r" if rapida else "s"
    s = getattr(_hilo, clave, None)
    if s is None:
        s = requests.Session()
        reintentos = (Retry(total=1, connect=1, read=1, status=1, backoff_factor=1,
                            status_forcelist=(500, 502, 503, 504), allowed_methods=("GET", "HEAD"),
                            raise_on_status=False) if rapida else
                      Retry(total=3, connect=3, read=2, status=2, backoff_factor=1.5,
                            status_forcelist=(500, 502, 503, 504), allowed_methods=("GET", "HEAD"),
                            respect_retry_after_header=True, raise_on_status=False))
        adaptador = HTTPAdapter(max_retries=reintentos, pool_connections=16, pool_maxsize=16)
        s.mount("https://", adaptador)
        s.mount("http://", adaptador)
        setattr(_hilo, clave, s)
    return s


def espera_429(r: requests.Response, intento: int) -> float:
    """Segundos a esperar tras un 429: lo que pida el servidor (Retry-After) o 20 s, 60 s, 120 s."""
    try:
        return min(float(r.headers.get("Retry-After", "")), 180.0)
    except ValueError:
        return (20.0, 60.0, 120.0)[min(intento, 2)]


def leer_json(ruta: Path, defecto=None):
    if not ruta.exists():
        return defecto
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


# ---------- cifrado de lo que entrega Meta ----------
# El repositorio es público y los términos de Meta limitan compartir lo que entrega su API. El texto y el
# enlace de cada publicación de Instagram se guardan cifrados con la clave AFLUENTES_CLAVE (un secreto de
# GitHub). La corrida los lee descifrados; en el repositorio solo se ve un bloque ilegible.
_CIFRADOS = ("titulo", "enlace")


def titulares_a_la_vista(arts: list[dict], k: int = 3, largo: int = 140) -> list[str]:
    """Titulares de ejemplo que se pueden dejar en un archivo público: nunca texto de Instagram. Si el grupo es solo de
    Instagram, dice de qué cuentas es. Hasta el 31-dic-2026 esos textos quedaban a la vista en el tablero (32 de sus 90
    titulares de ejemplo) y en estado/narrativas_ia.json, aunque en data/articulos estuvieran cifrados."""
    medios = [a["titulo"][:largo] for a in arts if a.get("canal") != "instagram" and a.get("titulo")]
    if medios or not arts:
        return medios[:k]
    return ["(solo Instagram: " + ", ".join(sorted({a["fuente"] for a in arts})[:4]) + ")"]


def representativo(n: dict, largo: int = 100) -> str:
    """El titular más central de un grupo, si es de un medio; si es de Instagram, otro del grupo que se pueda mostrar."""
    arts = sorted(n.get("articulos") or [], key=lambda a: a.get("titulo") != n.get("central"))
    return (titulares_a_la_vista(arts, 1, largo) or [n.get("id") or ""])[0]


def _fernet():
    """La clave sale del secreto AFLUENTES_CLAVE: cualquier frase larga sirve (se convierte en una clave de 32 bytes)."""
    frase = os.environ.get("AFLUENTES_CLAVE")
    if not frase:
        return None
    import base64
    import hashlib
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(frase.encode()).digest()))


def _cifrar(fila: dict, fer) -> dict:
    if fila.get("canal") != "instagram" or "cifrado" in fila:
        return fila
    datos = json.dumps({c: fila.get(c) for c in _CIFRADOS}, ensure_ascii=False).encode()
    salida = {k: v for k, v in fila.items() if k not in _CIFRADOS}
    salida["cifrado"] = fer.encrypt(datos).decode()
    return salida


def _descifrar(fila: dict, fer) -> dict:
    if "cifrado" not in fila:
        return fila
    if fer is None:  # sin la clave: queda sin texto, pero conserva el bloque cifrado si se vuelve a escribir
        return fila | {"titulo": "", "enlace": ""}
    salida = {k: v for k, v in fila.items() if k != "cifrado"}
    return salida | json.loads(fer.decrypt(fila["cifrado"].encode()))


def _preparar(filas: list[dict]) -> list[dict] | None:
    """Filas listas para guardar. En GitHub sin la clave, las publicaciones de Instagram no se guardan
    (mejor perderlas que dejarlas legibles en el repositorio público). Devuelve None si no hay nada que cambiar."""
    if not any(f.get("canal") == "instagram" and "cifrado" not in f for f in filas):
        return None
    fer = _fernet()
    if fer is None:
        if os.environ.get("GITHUB_ACTIONS"):
            log.warning("Falta el secreto AFLUENTES_CLAVE: las publicaciones de Instagram no se guardan")
            return [f for f in filas if f.get("canal") != "instagram" or "cifrado" in f]
        return None  # computador local: no se sube a ningún lado
    return [_cifrar(f, fer) for f in filas]


def anexar_jsonl(ruta: Path, filas: list[dict]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    listas = _preparar(filas)
    if listas is not None:
        filas = listas
    with open(ruta, "a", encoding="utf-8") as f:
        for fila in filas:
            f.write(json.dumps(fila, ensure_ascii=False) + "\n")


def leer_jsonl(ruta: Path) -> list[dict]:
    if not ruta.exists():
        return []
    with open(ruta, encoding="utf-8") as f:
        filas = [json.loads(l) for l in f if l.strip()]
    if any("cifrado" in x for x in filas):
        fer = _fernet()
        filas = [_descifrar(x, fer) for x in filas]
    return filas


def reescribir_jsonl(ruta: Path, filas: list[dict]) -> None:
    """Reemplaza el archivo completo (cifrando lo que corresponda), de una vez."""
    listas = _preparar(filas)
    if listas is not None:
        filas = listas
    tmp = ruta.with_name(ruta.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        for fila in filas:
            f.write(json.dumps(fila, ensure_ascii=False) + "\n")
    os.replace(tmp, ruta)


def cifrar_guardados() -> int:
    """Cifra las publicaciones de Instagram que hayan quedado sin cifrar en data/articulos. Devuelve cuántas."""
    total = 0
    for ruta in sorted((DATOS / "articulos").glob("*.jsonl")):
        with open(ruta, encoding="utf-8") as f:
            crudas = [json.loads(l) for l in f if l.strip()]
        n = sum(1 for x in crudas if x.get("canal") == "instagram" and "cifrado" not in x)
        if not n:
            continue
        if _fernet() is None:  # sin clave no se toca nada: se cifran cuando exista el secreto
            if os.environ.get("GITHUB_ACTIONS"):
                log.warning("Falta el secreto AFLUENTES_CLAVE: quedan publicaciones de Instagram sin cifrar")
            return 0
        nuevas = _preparar(crudas)
        tmp = ruta.with_name(ruta.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            for fila in nuevas:
                f.write(json.dumps(fila, ensure_ascii=False) + "\n")
        os.replace(tmp, ruta)
        total += n
    return total


_MEDIDA = re.compile(r"\b\d+([.,]\d+)?(cm|mm|mts?|kg|grs?|lts?|ml|cc|gb|tb|mah)\b|\b\d+([.,]\d+)?\s?x\s?\d+([.,]\d+)?\s?(cm|mm|m|mts)?\b|\d+([.,]\d+)?/\d+\"", re.I)
_CODIGO = re.compile(r"\b(?=[A-Z0-9-]*\d{3,})(?=[A-Z0-9-]*[A-Z]{2,})[A-Z0-9-]{6,}\b")
_BASURA = re.compile(r"\.pdf\b|^b[uú]squeda:|results? with digital objects|\bpage \d+ of \d+|todos los derechos reservados|"
                     r"^untitled$|iniciar sesi[oó]n|^cerrar$|^suscr[ií]bete$|^suscribirse$|compra online|^edici[oó]n impresa$|"
                     # avisos de empleo y concursos (no son opinión)
                     r"^se (busca|necesita|requiere)n? (una? |unos |unas )?(m[eé]dic|profesional|t[eé]cnic|enfermer|docente|profesor|personal|"
                     r"ingenier|abogad|psic[oó]log|asistente|secretari|vendedor|operari|conductor|guardia|kinesi|nutri|"
                     r"matr[oó]n|tens\b|auxiliar|educador|trabajador|cuidador|administrativ|encargad|jefe|coordinador|analista)|proceso de (selecci[oó]n|admisi[oó]n)|^oferta(s)? (de )?(empleo|trabajo)|"
                     r"llamado a concurso|^concurso p[uú]blico|"
                     # avisos legales que algunos diarios publican como entradas (órdenes de no pago, extractos judiciales)
                     r"^orden(es)? de no pago|^extracto( de)? (notificaci[oó]n|inscripci[oó]n|posesi[oó]n)|fe de erratas|"
                     r"^citaci[oó]n( a)? junta|^aviso legal", re.I)
# Páginas de sección, autor, etiqueta o archivo que Google y los sitemaps entregan como si fueran titulares
# («Ley Rep - Página 23 de 23», «incendios de interfaz archivos», «Noticias sobre : Gustavo Meza»,
# «Nakary Borges: últimas noticias»). Eran unas 560 a la semana: gastaban IA e inflaban «otros».
_PAGINA = re.compile(r"\barchivos?(\s*[-–|]\s*p[aá]gina \d+( de \d+)?)?\s*$|\bp[aá]gina \d+( de \d+)?\s*$|"
                     r"^noticias (de|sobre)\b\s*:?\s*[^:]{0,50}$|"
                     r":\s*(las )?([uú]ltimas )?noticias( y reportajes)?( publicad[oa]s)?\s*$|^hemeroteca\b|"
                     r"^(todas las |[uú]ltimas )?noticias$|"
                     r"^todo sobre\b.{0,60}?(en videos?,? fotos y m[aá]s)?\s*$", re.I)  # páginas de etiqueta («Todo sobre Anglo American en video, fotos y más»)
_RUTA_AVISOS = re.compile(r"/avisos?[-_]legal(es)?/", re.I)
_CANALES_WEB = ("google", "rss", "gdelt", "sitio")
# Episodios de programas y guías de transmisión: se repiten con la fecha y no son narrativas
_DIA = r"(lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo|monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
_MES = r"(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)"
# Antes una sola regla botaba todo titular que terminara en «lunes 28 de diciembre» o empezara con «cómo ver», y se
# perdían noticias reales («Anuncian corte de agua… este lunes 28 de diciembre», «Alerta roja por calor extremo… este
# martes 29 de diciembre», «Cómo ver el eclipse solar»), sin dejar rastro (verificado el 28-dic-2026). Ahora la fecha
# solo lo hace programa si casi no queda nada más en el titular o si dice que es un programa, episodio o edición.
_SIEMPRE_PROGRAMA = re.compile(r"\bhor[oó]scopo\b|resultados? (del )?(kino|loto)\b|"
                               r"\btramo de \d{1,2}:\d{2}\b|"  # tramos de radio («ADN Hoy (15/12 - Tramo de 08:00…)»)
                               rf"\ba la hora,?\s+\d{{1,2}}\s+de\s+{_MES}\b|"  # «Meganoticias A La Hora 10 de Diciembre»
                               r"\bresultados? en vivo\b|\bsigue aqu[ií] en vivo\b|"  # enlaces a transmisiones
                               # Prueba de dos semanas (15 a 28-dic-2026), unos 600 que pasaban: grillas de programación
                               # («Programación de Boxeo para 26 de may. de 2027»), fichas automáticas de partidos de
                               # ESPN («Fulham vs. Brighton (26 de Dic., 2026) Estadísticas…») y sorteos del Kino o Loto.
                               r"^programaci[oó]n de .{1,50}? para (este |el )?.{0,12}\d{1,2} de [a-z]{3}|"
                               r"\(\d{1,2} de [a-z]{3}\.,? \d{4}\)|"
                               r"\bsorteo \d+ del? (kino|loto)\b|\b(kino|loto)\b.{0,20}\bsorteo \d+", re.I)
_CAPITULO = re.compile(r"\bcap[ií]tulo \d+\b", re.I)
# La fecha al final del titular, aunque después venga el nombre del medio («Tu Día | Martes 15 de Diciembre | Canal 13»).
_TRAS_FECHA = r"(\s*[|•]\s*[^|•\n]{1,40})?\.?\s*$"
_FECHA_FINAL = re.compile(rf"\b{_DIA},?\s+\d{{1,2}}\s+(de\s+)?{_MES}(\s+(de\s+|del\s+)?\d{{4}})?{_TRAS_FECHA}|"
                          rf"[-–|]\s*{_DIA}?\s*\d{{1,2}}\s+de\s+{_MES}(\s+(de\s+|del\s+)?\d{{4}})?{_TRAS_FECHA}", re.I)
_FECHA = re.compile(rf"\b\d{{1,2}}\s+de\s+{_MES}\b", re.I)
_FECHA_NUMERICA = re.compile(r"\b\d{1,2}[-/]\d{1,2}[-/]\d{4}\b")
# Listados generados con fecha numérica y en inglés («UBB 1 04-12-2026 Friday 04 de December de 2026 • RESULTADOS…»)
_LISTADO = re.compile(r"\b\d{1,2}-\d{1,2}-\d{4}\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I)
_ES_PROGRAMA = re.compile(r"\b(programa( completo)?|cap[ií]tulo|episodio|edici[oó]n|noticiero|bolet[ií]n|matinal|"
                          r"podcast|en vivo|noticias (central|prime|tarde|mediod[ií]a|al d[ií]a))\b", re.I)
_TRANSMISION = re.compile(r"\b(en vivo|online|en directo|tv|televisi[oó]n|canal(es)?|streaming|transmisi[oó]n|gratis|"
                          r"horario|partido|vs\.?|final|cl[aá]sico|pel[ií]cula|serie|programaci[oó]n|se[nñ]al)\b", re.I)
_EN_VIVO = re.compile(r"^\W*en vivo\b|\bsigue (aqu[ií] )?en vivo\b", re.I)
_DEPORTE_VIVO = re.compile(r"\b(vs\.?|partido|gol(es)?|minuto a minuto del partido|marcador|transmisi[oó]n|se[nñ]al)\b", re.I)


def _n_palabras(texto: str) -> int:
    return len([w for w in re.split(r"\s+", texto) if any(c.isalnum() for c in w)])


def es_programa(titulo: str) -> bool:
    """Episodios de programas, noticieros del día y guías de transmisión: se repiten con la fecha y no son noticias.
    Un titular que trae una noticia y además una fecha («Corte de agua en Maipú este lunes 28 de diciembre») no lo es."""
    t = titulo.strip()
    if _SIEMPRE_PROGRAMA.search(t) or _LISTADO.search(t):
        return True
    # «Jet Set - Capítulo 82», «Gran Hermano Chile | Capítulo 6 | Temporada 3»: listados de episodios. Una nota sobre un
    # capítulo («Andrea sufrirá… en el capítulo 87 de La Baronesa») tiene más texto y queda.
    if _CAPITULO.search(t) and _n_palabras(_CAPITULO.sub(" ", t)) <= 6:
        return True
    for patron in (_FECHA_FINAL, _FECHA_NUMERICA):
        m = patron.search(t)
        if m:
            resto = re.sub(r"[-–|()\[\]:]+", " ", t[:m.start()] + " " + t[m.end():])
            if _n_palabras(resto) <= 5 or _ES_PROGRAMA.search(resto):
                return True
    if re.search(r"\b(d[oó]nde|c[oó]mo) ver\b", t, re.I) and _TRANSMISION.search(t):
        return True
    m = _EN_VIVO.search(t)
    if m:  # «EN VIVO | Incendio forestal en Viña: minuto a minuto» es noticia; «EN VIVO: Colo Colo vs U» no
        resto = t[:m.start()] + " " + t[m.end():]
        if (_n_palabras(resto) <= 5 or _DEPORTE_VIVO.search(resto) or _ES_PROGRAMA.search(resto)
                or _FECHA.search(resto)):
            return True
    return False


# Publicidad de apuestas y casinos (unos 950 «titulares» en dos semanas de dic-2026, casi todos de medios deportivos):
# no son noticias. Una noticia sobre la ley de apuestas en línea no calza con estas frases.
_PUBLICIDAD = re.compile(r"\bc[oó]digos? (promocional(es)?|de (bono|promoci[oó]n|referido))\b|\bbonos? de bienvenida\b|"
                         r"\b(nuevas |mejores )?casas? de apuestas? (online |en l[ií]nea )?(chile |en chile )?(20\d\d|para )|"
                         r"\bcasinos? online\b|\bmejores casinos\b|\bapuestas? (deportivas )?(gratis|sin dep[oó]sito)\b|"
                         r"\bfreebet\b|\bfree spins?\b|\bgiros gratis\b", re.I)


def _sin_sufijo(titulo: str, fuente: str = "", dominio: str = "") -> str:
    """Quita el « - Nombre del medio» que Google Noticias agrega al final, solo si ese final es el medio."""
    partes = re.split(r"\s+[-–|]\s+", titulo.strip())
    if len(partes) < 2:
        return titulo.strip().lstrip("-–| ").strip()
    ref = set(normalizar(fuente + " " + dominio.split("/")[0].replace(".", " ")).split()) - {"cl", "com", "www", "de", "la", "el"}
    compacto = re.sub(r"[^a-z0-9]", "", normalizar(fuente + dominio.split("/")[0]))

    def es_medio(x: str) -> bool:
        c = re.sub(r"[^a-z0-9]", "", normalizar(x))
        return bool(set(normalizar(x).replace(".", " ").split()) & ref) or (len(c) >= 4 and (c in compacto or compacto in c))

    while len(partes) > 1 and (not partes[-1] or es_medio(partes[-1])):
        partes.pop()
    return " - ".join(partes).strip().lstrip("-–| ").strip()


# Etiquetas de sección que algunos medios ponen antes de un titular real («VIDEO | …», «EXCLUSIVO | …»).
_SECCIONES_TITULAR = {"video", "videos", "fotos", "galeria", "exclusivo", "urgente", "actualidad", "opinion",
                      "entrevista", "columna", "reportaje", "envivo", "minuto", "nacional", "internacional",
                      "politica", "economia", "deportes", "tendencias", "regiones", "policial", "breaking"}


def es_ruido(a: dict) -> str | None:
    """Motivo si el «titular» no es una noticia (ficha de producto, menú, portada de sección, PDF), o None."""
    titulo = (a.get("titulo") or "").strip()
    if es_programa(titulo):
        return "programa"
    if _PUBLICIDAD.search(titulo):
        return "publicidad"
    if a.get("canal") not in _CANALES_WEB:
        return None
    if _RUTA_AVISOS.search(a.get("enlace") or ""):
        return "aviso legal"
    if titulo[:1] in "-–|":  # Google no encontró titular: solo queda el nombre del sitio
        return "vacío"
    base = _sin_sufijo(titulo, a.get("fuente", ""), a.get("dominio") or "")
    if not base:
        return "vacío"
    ref = set(normalizar(a.get("fuente", "") + " " + (a.get("dominio") or "").replace(".", " ")).split())
    if set(normalizar(base).split()) <= ref | {"de", "del", "la", "el", "los", "las", "y"}:
        return "vacío"  # el «titular» es el nombre de la fuente
    if _BASURA.search(base) or _PAGINA.search(base):
        return "no es noticia"
    if _MEDIDA.search(base) or _CODIGO.search(base):
        return "producto"
    if len([w for w in base.split() if any(c.isalnum() for c in w)]) < 4:
        return "corto"
    partes = [x for x in re.split(r"\s+[-–|]\s+", base) if x]
    if len(partes) >= 2 and len(partes[0].split()) == 1 and normalizar(partes[0]) not in _SECCIONES_TITULAR:
        return "no es noticia"  # título de página («Vancouver - Revista ... - Universidad»), no un titular
    return None


def sitios_tienda() -> set[str]:
    return set(ajustes().get("sitios_tienda") or [])


def articulos_recientes(dias: int, hasta: dt.date | None = None) -> list[dict]:
    """Todos los titulares guardados de los últimos `dias` días, sin duplicados ni ruido."""
    hasta = hasta or hoy()
    tiendas = sitios_tienda()
    # Cada publicación toma el nicho que su fuente tiene HOY en la configuración (si la fuente se movió de
    # nicho, sus publicaciones antiguas no quedan en el nicho viejo).
    actual = {f["nombre"]: (nid, f.get("secundario")) for nid, n in nichos().items() for f in n.get("fuentes") or []}
    vistos, salida = set(), []
    for i in range(dias):
        dia = hasta - dt.timedelta(days=i)
        for a in leer_jsonl(DATOS / "articulos" / f"{dia.isoformat()}.jsonl"):
            if not a.get("titulo") or es_ruido(a) or (a.get("canal") in _CANALES_WEB and a.get("dominio") in tiendas):
                continue
            # Mismo enlace, o mismo titular de la misma fuente (Google cambia el enlace de una misma nota)
            claves = {a.get("enlace") or None, (a["fuente"], normalizar(a["titulo"])[:120])} - {None}
            if claves & vistos:
                continue
            vistos |= claves
            if a["fuente"] not in actual:
                continue  # fuente que se sacó de la configuración (o se reemplazó): sus publicaciones ya no cuentan
            a["nicho"], a["secundario"] = actual[a["fuente"]]
            salida.append(a)
    return salida


@functools.lru_cache(maxsize=300_000)
def normalizar(texto: str) -> str:
    """Minúsculas y sin tildes, para comparar palabras. Se guarda en memoria: los mismos titulares se normalizan
    muchas veces en una corrida."""
    texto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


def contiene(texto: str, palabras: list[str]) -> bool:
    t = " " + re.sub(r"[^a-z0-9ñ ]", " ", normalizar(texto)) + " "
    return any(f" {normalizar(p)} " in t for p in palabras)


# ---------------- uso de la API de Claude ----------------

USO_IA: dict[str, dict[str, int]] = {}


def registrar_uso(tarea: str, respuesta) -> None:
    """Suma los tokens de una llamada a Claude (para el registro de gasto de la corrida)."""
    u = getattr(respuesta, "usage", None)
    d = USO_IA.setdefault(tarea, {"llamadas": 0, "entrada": 0, "salida": 0})
    d["llamadas"] += 1
    d["entrada"] += int(getattr(u, "input_tokens", 0) or 0) + int(getattr(u, "cache_creation_input_tokens", 0) or 0)
    leidos = int(getattr(u, "cache_read_input_tokens", 0) or 0)  # tokens leídos de la caché: cuestan un décimo
    if leidos:
        d["cache"] = d.get("cache", 0) + leidos
    d["salida"] += int(getattr(u, "output_tokens", 0) or 0)


def guardar_uso(fecha: str) -> dict:
    """Agrega la corrida a data/estado/uso_ia.json (últimas 90) y devuelve el resumen para el dashboard."""
    ruta = DATOS / "estado" / "uso_ia.json"
    hist = leer_json(ruta, {"corridas": []})
    corrida = {"fecha": fecha, "por_tarea": dict(USO_IA),
               "entrada": sum(d["entrada"] for d in USO_IA.values()), "salida": sum(d["salida"] for d in USO_IA.values()),
               "llamadas": sum(d["llamadas"] for d in USO_IA.values())}
    hist["corridas"] = (hist.get("corridas", []) + [corrida])[-90:]
    escribir_json(ruta, hist)
    mes = fecha[:7]
    del_mes = [c for c in hist["corridas"] if c["fecha"].startswith(mes)]
    return {"corrida": corrida, "mes": mes, "mes_entrada": sum(c["entrada"] for c in del_mes),
            "mes_salida": sum(c["salida"] for c in del_mes), "mes_llamadas": sum(c["llamadas"] for c in del_mes),
            "corridas_mes": len(del_mes)}


def extraer_json(texto: str, abre: str = "{"):
    """El primer objeto (o lista, con abre="[") JSON de una respuesta de la IA, aunque venga con texto antes o
    después, o con un segundo bloque («Extra data»: así se perdió la unión de narrativas el 22-dic-2026)."""
    i = texto.find(abre)
    if i < 0:
        raise ValueError("la respuesta no trae JSON")
    return json.JSONDecoder().raw_decode(texto[i:])[0]


TEMPERATURA = {"lectura": 0.3}  # el resto (agenda, narrativas, fusión) va en 0
_SIN_TEMPERATURA = False
_SIN_SISTEMA = False


def preguntar_claude(tarea: str, prompt: str, max_tokens: int, cliente=None, sistema: str | None = None) -> str:
    """Llama a Claude sin razonamiento extendido (más barato) y devuelve solo el texto de la respuesta.

    Algunos modelos devuelven primero un bloque de razonamiento: se ignoran los bloques que no son texto.
    `sistema`: instrucciones fijas que se repiten en cada llamada (las definiciones de los temas): van aparte y
    marcadas para la caché de Claude, que las cobra a una fracción desde la segunda llamada.
    """
    if cliente is None:
        import anthropic
        cliente = anthropic.Anthropic()
    args = dict(model=ajustes()["modelo_ia"], max_tokens=max_tokens, thinking={"type": "disabled"},
                messages=[{"role": "user", "content": prompt}])
    if sistema:
        args["system"] = [{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}]
    # Clasificar sin azar: con la temperatura por defecto, el mismo grupo de titulares recibía un juicio distinto en
    # cada corrida (el 22-dic-2026 quedaron 7 narrativas en una y 13 en otra, con los mismos datos). La minuta, que es
    # redacción, queda con un poco de variación.
    global _SIN_TEMPERATURA
    if not _SIN_TEMPERATURA:
        args["temperature"] = TEMPERATURA.get(tarea, 0.0)
    global _SIN_SISTEMA
    if sistema and _SIN_SISTEMA:  # la librería no aceptó instrucciones aparte: van al comienzo del mensaje
        args.pop("system", None)
        args["messages"] = [{"role": "user", "content": sistema + "\n\n" + prompt}]
    try:
        r = cliente.messages.create(**args)
    except Exception as exc:
        if "system" in args and any(x in str(exc).lower() for x in ("system", "cache_control")):
            log.info("Claude no aceptó instrucciones con caché (%s): van en el mensaje.", str(exc)[:120])
            _SIN_SISTEMA = True
            return preguntar_claude(tarea, prompt, max_tokens, cliente, sistema)
        if "temperature" not in args or "temperature" not in str(exc).lower():
            raise
        # Con el modelo y la librería actuales (dic-2026) no se acepta: la estabilidad la da marcos.decidir().
        log.info("El modelo no acepta temperatura (%s): se llama sin ella.", str(exc)[:120])
        _SIN_TEMPERATURA = True
        args.pop("temperature")
        r = cliente.messages.create(**args)
    registrar_uso(tarea, r)
    return "".join(getattr(b, "text", "") for b in r.content if getattr(b, "type", "") == "text")
