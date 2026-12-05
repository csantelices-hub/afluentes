"""Utilidades compartidas: rutas, lectura de configuración y archivos de datos."""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import unicodedata
from pathlib import Path

import yaml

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
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)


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


def articulos_recientes(dias: int, hasta: dt.date | None = None) -> list[dict]:
    """Todos los titulares guardados de los últimos `dias` días, sin duplicados."""
    hasta = hasta or hoy()
    vistos, salida = set(), []
    for i in range(dias):
        dia = hasta - dt.timedelta(days=i)
        for a in leer_jsonl(DATOS / "articulos" / f"{dia.isoformat()}.jsonl"):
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
