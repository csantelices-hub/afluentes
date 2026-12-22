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


# Lo que sigue a una institución y dice que es de otro país: «gobierno de Brasil», «senado estadounidense».
_EXTRANJERO = re.compile(
    r"^(?:de |del |de la |de los )?(?:estados unidos|ee ?uu|eeuu|estadounidense\w*|norteamerican\w*|argentin\w*|brasil\w*|"
    r"peru\b|peruan\w*|bolivia\w*|venezuel\w*|mexic\w*|espan\w*|francia|frances\w*|alemania|aleman\w*|reino unido|"
    r"britanic\w*|israel\w*|rusia|rus[oa]s?\b|ucrania\w*|china|chin[oa]s?\b|iran\b|irani\w*|colombia\w*|ecuador\w*|"
    r"uruguay\w*|paraguay\w*|cuba\b|cuban\w*|nicaragu\w*|italia\w*|japon\w*|corea\w*|trump|milei|lula|maduro|"
    r"netanyahu|putin|petro|boluarte|sheinbaum)")
_TIPOS_PAIS = {"gobierno", "congreso_justicia", "servicio"}
_TIPO: dict | None = None


def en_titulo(titulo: str) -> set[str]:
    texto = " " + re.sub(r"[^a-z0-9ñ ]", " ", normalizar(titulo)) + " "
    texto = re.sub(r"\s+", " ", texto)
    global _TIPO
    if _TIPO is None:
        _TIPO = tipos()
    tipo = _TIPO
    hallados = set()
    for alias, nombre in _alias():
        while alias in texto:
            i = texto.index(alias)
            despues = texto[i + len(alias):].lstrip(" ·")
            if not (tipo.get(nombre) in _TIPOS_PAIS and _EXTRANJERO.match(despues)):
                hallados.add(nombre)
            texto = texto[:i] + " · " + texto[i + len(alias):]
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


MIN_PREVIAS = 10  # menciones de la semana anterior para calcular un porcentaje de cambio


def _indice(arts: list[dict], pesos: dict) -> tuple[dict, Counter]:
    """(índice de cada actor, menciones). Índice = promedio, entre las fuentes del panel, de la parte de sus
    publicaciones que nombra al actor, con el peso fijo de cada fuente: no sube porque una fuente publique más."""
    n_fuente, m = Counter(a["fuente"] for a in arts), defaultdict(Counter)
    menciones = Counter()
    for a in arts:
        for x in a["actores"]:
            m[x][a["fuente"]] += 1
            menciones[x] += 1
    suma = sum(pesos.get(f, 0) for f in n_fuente) or 1e-9
    return {x: sum(pesos.get(f, 0) * v / n_fuente[f] for f, v in fs.items()) / suma for x, fs in m.items()}, menciones


def semana(arts: list[dict], previos: list[dict], k: int = 15, comp: dict | None = None) -> list[dict]:
    """Los actores más mencionados de la semana, con su reparto entre derecha, izquierda y ambientalismo.

    El cambio respecto de la semana anterior se mide solo con `comp` (el panel estable de comparacion.panel):
    antes se medía con todo lo recolectado, y un cambio en la recolección parecía un actor que subía."""
    marcar(arts)
    marcar(previos)
    c = Counter()
    lados = defaultdict(Counter)
    for a in arts:
        for n in a["actores"]:
            c[n] += 1
            if a["nicho"] in LADOS:
                lados[n][a["nicho"]] += 1
    cp = Counter(n for a in previos for n in a["actores"])
    t = tipos()
    if comp:
        ind_a, _ = _indice(comp["arts"], comp["pesos"])
        ind_p, men_p = _indice(comp["previos"], comp["pesos"])
    salida = []
    for n, v in c.most_common(k):
        cambio, nuevo = None, False
        if comp:
            # Con muy pocas menciones la semana anterior el porcentaje no dice nada (de 1 a 188 daba «+14.774 %»):
            # se marca como nuevo en la conversación, sin porcentaje.
            nuevo = men_p.get(n, 0) < MIN_PREVIAS
            if not nuevo and ind_p.get(n):
                cambio = round(100 * (ind_a.get(n, 0) - ind_p[n]) / ind_p[n])
        salida.append({"nombre": n, "tipo": t.get(n, ""), "menciones": v, "previas": cp.get(n, 0),
                       "por_mil": round(1000 * v / len(arts), 1) if arts else None, "cambio_pct": cambio,
                       "nuevo": nuevo, "lados": dict(lados[n])})
    return salida
