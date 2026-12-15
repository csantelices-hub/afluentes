"""Actores: personas públicas e instituciones de las que se habla, por tema y por lado.

Se reconocen por config/actores.yaml (nombre y alias como palabras completas).
Primero se buscan los alias largos y se tapan, para que «Felipe Kast» no cuente
también como «Kast». Nunca se cuentan personas comunes: solo lo que está en la lista.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .comun import leer_yaml, normalizar

LADOS = ("derecha", "izquierda", "ambientalismo")
_ALIAS: list[tuple[str, str]] | None = None


def lista() -> list[dict]:
    return leer_yaml("actores.yaml")["actores"]


def tipos() -> dict[str, str]:
    return {a["nombre"]: a.get("tipo", "") for a in lista()}


def _alias() -> list[tuple[str, str]]:
    global _ALIAS
    if _ALIAS is None:
        pares = [(f" {normalizar(al)} ", a["nombre"]) for a in lista() for al in [a["nombre"]] + a.get("alias", [])]
        _ALIAS = sorted(set(pares), key=lambda p: -len(p[0]))  # los más largos primero
    return _ALIAS


def en_titulo(titulo: str) -> set[str]:
    texto = " " + re.sub(r"[^a-z0-9ñ ]", " ", normalizar(titulo)) + " "
    texto = re.sub(r"\s+", " ", texto)
    hallados = set()
    for alias, nombre in _alias():
        if alias in texto:
            hallados.add(nombre)
            texto = texto.replace(alias, " · ")
    return hallados


def _propios() -> dict[str, list[str]]:
    return {a["nombre"]: [normalizar(x) for x in [a["nombre"]] + a.get("alias", [])] for a in lista()}


def marcar(arts: list[dict]) -> None:
    """Pone a.actores. No cuenta a una organización cuando es ella misma la que publica (FIMA hablando de FIMA)."""
    propios = _propios()
    for a in arts:
        if "actores" not in a:
            fuente = " " + re.sub(r"[^a-z0-9ñ ]", " ", normalizar(a.get("fuente", ""))) + " "
            a["actores"] = sorted(n for n in en_titulo(a["titulo"])
                                  if not any(f" {al} " in fuente for al in propios.get(n, [])))


def resumen(arts: list[dict], k: int = 6) -> dict:
    """Actores más mencionados (en cuántas publicaciones) en total y en cada lado."""
    marcar(arts)
    total, por_lado = Counter(), defaultdict(Counter)
    for a in arts:
        for nombre in a["actores"]:
            total[nombre] += 1
            if a["nicho"] in LADOS:
                por_lado[a["nicho"]][nombre] += 1
    t = tipos()
    fila = lambda c: [{"nombre": n, "tipo": t.get(n, ""), "menciones": v} for n, v in c.most_common(k)]
    return {"total": fila(total), **{lado: fila(por_lado[lado]) for lado in LADOS}}


def por_tema(arts: list[dict], k: int = 6) -> dict[str, dict]:
    grupos = defaultdict(list)
    for a in arts:
        grupos[a.get("tema", "otros")].append(a)
    return {tema: resumen(xs, k) for tema, xs in grupos.items()}


def semana(arts: list[dict], previos: list[dict], k: int = 15) -> list[dict]:
    """Los actores más mencionados de la semana, con su reparto entre derecha, izquierda y ambientalismo."""
    marcar(arts)
    marcar(previos)
    c, cp = Counter(), Counter()
    lados = defaultdict(Counter)
    for a in arts:
        for n in a["actores"]:
            c[n] += 1
            if a["nicho"] in LADOS:
                lados[n][a["nicho"]] += 1
    for a in previos:
        for n in a["actores"]:
            cp[n] += 1
    t = tipos()
    # El cambio se mide en menciones por cada 1.000 publicaciones: el total de publicaciones también cambia
    # de una semana a otra (por ejemplo, cuando se agregan fuentes).
    tasa = lambda v, n: 1000 * v / n if n else None
    salida = []
    for n, v in c.most_common(k):
        ahora, antes = tasa(v, len(arts)), tasa(cp.get(n, 0), len(previos))
        cambio = round(100 * (ahora - antes) / antes) if ahora is not None and antes else None
        salida.append({"nombre": n, "tipo": t.get(n, ""), "menciones": v, "previas": cp.get(n, 0),
                       "por_mil": round(ahora, 1) if ahora is not None else None, "cambio_pct": cambio, "lados": dict(lados[n])})
    return salida
