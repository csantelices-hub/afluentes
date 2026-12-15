"""Utilidades compartidas: rutas, lectura de configuración y archivos de datos."""
from __future__ import annotations

import datetime as dt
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


def leer_yaml(nombre: str) -> dict:
    with open(CONFIG / nombre, encoding="utf-8") as f:
        return yaml.safe_load(f)


def ajustes() -> dict:
    return leer_yaml("ajustes.yaml")


def nichos() -> dict:
    return leer_yaml("nichos.yaml")["nichos"]


def temas_fijos() -> list[dict]:
    return leer_yaml("temas_fijos.yaml")["temas"]


def marcos() -> list[dict]:
    return leer_yaml("marcos.yaml")["marcos"]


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


def sesion() -> requests.Session:
    """Una sesión HTTP por hilo, con conexiones reutilizadas y reintentos ante fallas pasajeras
    (cortes de conexión y errores 500/502/503/504). Los 429 (demasiadas consultas) no se reintentan
    aquí: cada recolector decide cuánto esperar."""
    s = getattr(_hilo, "s", None)
    if s is None:
        s = requests.Session()
        reintentos = Retry(total=3, connect=3, read=2, status=2, backoff_factor=1.5,
                           status_forcelist=(500, 502, 503, 504), allowed_methods=("GET", "HEAD"),
                           respect_retry_after_header=True, raise_on_status=False)
        adaptador = HTTPAdapter(max_retries=reintentos, pool_connections=16, pool_maxsize=16)
        s.mount("https://", adaptador)
        s.mount("http://", adaptador)
        _hilo.s = s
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


def anexar_jsonl(ruta: Path, filas: list[dict]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with open(ruta, "a", encoding="utf-8") as f:
        for fila in filas:
            f.write(json.dumps(fila, ensure_ascii=False) + "\n")


def leer_jsonl(ruta: Path) -> list[dict]:
    if not ruta.exists():
        return []
    with open(ruta, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


_MEDIDA = re.compile(r"\b\d+([.,]\d+)?(cm|mm|mts?|kg|grs?|lts?|ml|cc|gb|tb|mah)\b|\b\d+([.,]\d+)?\s?x\s?\d+([.,]\d+)?\s?(cm|mm|m|mts)?\b|\d+([.,]\d+)?/\d+\"", re.I)
_CODIGO = re.compile(r"\b(?=[A-Z0-9-]*\d{3,})(?=[A-Z0-9-]*[A-Z]{2,})[A-Z0-9-]{6,}\b")
_BASURA = re.compile(r"\.pdf\b|^b[uú]squeda:|results? with digital objects|\bpage \d+ of \d+|todos los derechos reservados|"
                     r"^untitled$|iniciar sesi[oó]n|^cerrar$|^suscr[ií]bete$|^suscribirse$|compra online|^edici[oó]n impresa$|"
                     # avisos de empleo y concursos (no son opinión)
                     r"^se (busca|necesita|requiere)n? |proceso de (selecci[oó]n|admisi[oó]n)|^oferta(s)? (de )?(empleo|trabajo)|"
                     r"llamado a concurso|^concurso p[uú]blico", re.I)
_CANALES_WEB = ("google", "rss", "gdelt", "sitio")
# Episodios de programas y guías de transmisión: se repiten con la fecha y no son narrativas
_DIA = r"(lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo|monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
_MES = r"(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)"
_PROGRAMA = re.compile(rf"\b{_DIA},?\s+\d{{1,2}}\s+(de\s+)?{_MES}(\s+(de\s+)?\d{{4}})?\.?\s*$|"
                       rf"[-–|]\s*{_DIA}?\s*\d{{1,2}}\s+de\s+{_MES}(\s+(de\s+)?\d{{4}})?\.?\s*$|"
                       r"\b\d{2}-\d{2}-\d{4}\b|^(d[oó]nde|c[oó]mo) ver\b|\bhor[oó]scopo\b|resultados? (del )?(kino|loto)\b", re.I)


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


def es_ruido(a: dict) -> str | None:
    """Motivo si el «titular» no es una noticia (ficha de producto, menú, portada de sección, PDF), o None."""
    titulo = (a.get("titulo") or "").strip()
    if _PROGRAMA.search(titulo):
        return "programa"
    if a.get("canal") not in _CANALES_WEB:
        return None
    if titulo[:1] in "-–|":  # Google no encontró titular: solo queda el nombre del sitio
        return "vacío"
    base = _sin_sufijo(titulo, a.get("fuente", ""), a.get("dominio") or "")
    if not base:
        return "vacío"
    ref = set(normalizar(a.get("fuente", "") + " " + (a.get("dominio") or "").replace(".", " ")).split())
    if set(normalizar(base).split()) <= ref | {"de", "del", "la", "el", "los", "las", "y"}:
        return "vacío"  # el «titular» es el nombre de la fuente
    if _BASURA.search(base):
        return "no es noticia"
    if _MEDIDA.search(base) or _CODIGO.search(base):
        return "producto"
    if len([w for w in base.split() if any(c.isalnum() for c in w)]) < 4:
        return "corto"
    partes = [x for x in re.split(r"\s+[-–|]\s+", base) if x]
    if len(partes) >= 2 and len(partes[0].split()) == 1:
        return "no es noticia"  # título de página («Vancouver - Revista ... - Universidad»), no un titular
    return None


def sitios_tienda() -> set[str]:
    return set(ajustes().get("sitios_tienda") or [])


def articulos_recientes(dias: int, hasta: dt.date | None = None) -> list[dict]:
    """Todos los titulares guardados de los últimos `dias` días, sin duplicados ni ruido."""
    hasta = hasta or hoy()
    tiendas = sitios_tienda()
    vistos, salida = set(), []
    for i in range(dias):
        dia = hasta - dt.timedelta(days=i)
        for a in leer_jsonl(DATOS / "articulos" / f"{dia.isoformat()}.jsonl"):
            if es_ruido(a) or (a.get("canal") in _CANALES_WEB and a.get("dominio") in tiendas):
                continue
            clave = a.get("enlace") or (a["fuente"], a["titulo"])
            if clave in vistos:
                continue
            vistos.add(clave)
            salida.append(a)
    return salida


def normalizar(texto: str) -> str:
    """Minúsculas y sin tildes, para comparar palabras."""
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
    d["entrada"] += int(getattr(u, "input_tokens", 0) or 0)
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


def preguntar_claude(tarea: str, prompt: str, max_tokens: int, cliente=None) -> str:
    """Llama a Claude sin razonamiento extendido (más barato) y devuelve solo el texto de la respuesta.

    Algunos modelos devuelven primero un bloque de razonamiento: se ignoran los bloques que no son texto.
    """
    if cliente is None:
        import anthropic
        cliente = anthropic.Anthropic()
    r = cliente.messages.create(model=ajustes()["modelo_ia"], max_tokens=max_tokens, thinking={"type": "disabled"},
                                messages=[{"role": "user", "content": prompt}])
    registrar_uso(tarea, r)
    return "".join(getattr(b, "text", "") for b in r.content if getattr(b, "type", "") == "text")
