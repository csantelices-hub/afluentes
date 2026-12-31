"""Vigía: busca lo muy hablado que no quedó en ninguna narrativa.

Las narrativas salen de agrupar titulares parecidos. Si cada medio titula distinto, la misma noticia queda partida en
varios grupos chicos y ninguno alcanza a mostrarse (pasó con el alza de las bencinas del 24-dic-2026: 23 medios, y el
grupo mayor tuvo 12). El vigía mira lo mismo por otro camino, sin agrupar: qué palabras usan de pronto muchos medios
distintos, comparadas con los días anteriores, y si esas publicaciones están o no en las narrativas elegidas.

- Lo que se habló poco no se rescata: el piso es el tamaño de la narrativa más chica que se muestra en ese bloque
  (Cata, 31-dic-2026: es correcto omitir los temas de los que se habló poco).
- Lo que encuentra entra como candidata y pasa por la misma revisión que las demás (la IA puede descartarla).
- Lo que queda fuera se anota con su motivo en estado/vigia.json, para la revisión semanal.
"""
from __future__ import annotations

import datetime as dt
import functools
import hashlib
import re
from collections import Counter, defaultdict

from . import narrativas
from .comun import ajustes, normalizar

BASE = {"tramos": [[3, 3], [7, 1]], "alza": 3.0, "coherencia": 0.7, "cubierto": 0.25, "min_medios": 15,
        "rescate_max": 4, "temas_fuera": ["deporte_espectaculos", "estilo_vida", "religion", "animales", "otros"]}
# Palabras que suben con cualquier noticia y no distinguen un hecho.
VACIAS = narrativas.PARADAS | set(
    "anos personas gobierno presidente kast ministro ministra ministerio nacional noticias noticia video imagenes fin medio "
    "parte caso cuatro cinco mil millones primera primer mayor mejor grandes mejores claves detalles horas dias meses fecha "
    "actualidad hombre mujer autoridades navidad visperas feriado".split())


@functools.lru_cache(maxsize=100_000)
def _raiz(p: str) -> str:
    """Quita el plural, para que «bencinas» y «bencina» cuenten juntas."""
    if len(p) >= 6 and p.endswith("es") and p[-3] not in "aeiou":
        return p[:-2]
    return p[:-1] if len(p) >= 5 and p.endswith("s") else p


@functools.lru_cache(maxsize=200_000)
def terminos(titulo: str) -> frozenset:
    """Palabras y pares de palabras con contenido de un titular."""
    salida, previa = set(), None
    for p in re.findall(r"[a-zñ0-9]+", normalizar(titulo)):
        if p.isdigit():
            previa = None
            continue
        if p in VACIAS or len(p) < 3:
            continue
        r = _raiz(p)
        salida.add(r)
        if previa:
            salida.add(f"{previa} {r}")
        previa = r
    return frozenset(salida)


def _medios(arts: list[dict]) -> dict[str, set]:
    por = defaultdict(set)
    for a in arts:
        for t in terminos(a["titulo"]):
            por[t].add(a["fuente"])
    return por


def en_alza(arts: list[dict], fecha: dt.date, corte: int, cfg: dict) -> list[dict]:
    """Hechos que muchos medios nombran ahora y casi no nombraban antes. Se mira en tramos de distinto largo: los últimos
    3 días contra los 9 anteriores (lo que estalla) y los últimos 7 contra los 7 anteriores (lo que se habla toda la semana
    sin un día fuerte: así faltó la exención de contribuciones, con 30 medios, en el ensayo del 31-dic-2026)."""
    salida: list[dict] = []
    for dias, bases in cfg["tramos"]:
        for h in _en_alza(arts, fecha, corte, cfg, dias, bases):
            ids = {id(a) for a in h["articulos"]}
            if not any(len(ids & {id(a) for a in x["articulos"]}) >= 0.3 * min(len(ids), len(x["articulos"])) for x in salida):
                salida.append(h)
    return salida


def _en_alza(arts: list[dict], fecha: dt.date, corte: int, cfg: dict, d: int, bases: int) -> list[dict]:
    def tramo(k):  # k = 0: los últimos `d` días; 1, 2…: los tramos anteriores del mismo largo
        hasta, desde = fecha - dt.timedelta(days=d * k), fecha - dt.timedelta(days=d * (k + 1) - 1)
        return [a for a in arts if desde.isoformat() <= a["fecha"] <= hasta.isoformat()]
    ahora = tramo(0)
    antes = [_medios(t) for t in (tramo(k) for k in range(1, bases + 1)) if len(t) >= len(ahora) / 4]
    if not ahora or not antes:
        return []
    donde = defaultdict(set)
    for i, a in enumerate(ahora):
        for t in terminos(a["titulo"]):
            donde[t].add(i)
    suben = []
    for t, idx in donde.items():
        m = len({ahora[i]["fuente"] for i in idx})
        if m >= corte and (m + 1) / (sum(len(b.get(t, ())) for b in antes) / len(antes) + 1) >= cfg["alza"]:
            suben.append((m, t))
    hechos: list[dict] = []
    for m, t in sorted(suben, key=lambda x: (-x[0], -len(x[1]), x[1])):
        for h in hechos:  # dos palabras que comparten la mitad de sus publicaciones son el mismo hecho
            if len(donde[t] & h["_idx"]) / min(len(donde[t]), len(h["_idx"])) >= 0.5:
                h["terminos"].append(t)
                break
        else:
            hechos.append({"terminos": [t], "_idx": set(donde[t])})
    salida = []
    for h in hechos:
        suyos = [ahora[i] for i in h.pop("_idx")]
        # Una palabra suelta puede juntar cosas distintas («reforma»): se exige que las publicaciones compartan además
        # otras palabras propias, y se dejan solo las que las comparten.
        cuenta = Counter(t for a in suyos for t in terminos(a["titulo"]) if " " not in t)
        clave = set(h["terminos"][0].split())
        propias = [t for t, k in cuenta.most_common(12) if k >= 0.25 * len(suyos) and t not in clave]
        del_hecho = [a for a in suyos if any(t in terminos(a["titulo"]) for t in propias)]
        if not propias or len(del_hecho) / len(suyos) < cfg["coherencia"]:
            continue
        # La misma noticia sin la palabra que la delató («gasolinas» o «combustibles» en vez de «bencinas»): entra la
        # publicación que comparte al menos tres de las palabras propias.
        ya = {id(a) for a in del_hecho}
        del_hecho += [a for a in ahora if id(a) not in ya and len(terminos(a["titulo"]) & set(propias)) >= 3]
        medios = len({a["fuente"] for a in del_hecho})
        if medios < corte:
            continue
        tema = Counter(a.get("tema", "otros") for a in del_hecho).most_common(1)[0][0]
        central = max(del_hecho, key=lambda a: (len(terminos(a["titulo"]) & set(propias)), a["fecha"]))["titulo"]
        salida.append(h | {"propias": propias, "medios": medios, "tema": tema, "central": central, "articulos": del_hecho})
    return salida


def _clave(a: dict):
    return a.get("enlace") or (a.get("fuente"), a.get("titulo"))


def _textos(elegidas: list[dict]) -> list[set]:
    return [set().union(*(terminos(str(x)) for x in [n.get("nombre") or "", n.get("busqueda") or "", *(n.get("palabras") or [])]))
            for n in elegidas]


def parte_cubierta(hecho: dict, elegidas: list[dict]) -> float:
    """Qué parte de las publicaciones del hecho ya está en las narrativas elegidas, o trata de una de ellas."""
    dentro = {_clave(a) for n in elegidas for a in n.get("articulos") or []}
    textos = _textos(elegidas)
    si = sum(1 for a in hecho["articulos"] if _clave(a) in dentro or any(len(terminos(a["titulo"]) & t) >= 2 for t in textos))
    return si / len(hecho["articulos"])


def misma_noticia(hecho: dict, elegidas: list[dict]) -> dict | None:
    """La narrativa elegida que ya trata de este hecho aunque le falten publicaciones: al menos el 40 % de las suyas usa dos
    o más de las palabras del hecho. Sin esto, el desempleo del 31-dic-2026 salió dos veces (ensayo con la IA real)."""
    claves = set(hecho["terminos"][0].split()) | set(hecho["propias"])
    mejor, parte = None, 0.0
    for n in elegidas:
        arts = n.get("articulos") or []
        p = sum(1 for a in arts if len(terminos(a["titulo"]) & claves) >= 2) / len(arts) if arts else 0
        if p > parte:
            mejor, parte = n, p
    return mejor if parte >= 0.4 else None


def sumar(hecho: dict, n: dict) -> int:
    """Agrega a la narrativa las publicaciones del hecho que le faltaban. Devuelve cuántas."""
    ya = {_clave(a) for a in n["articulos"]}
    nuevas = [a for a in hecho["articulos"] if _clave(a) not in ya]
    n["articulos"] = n["articulos"] + nuevas
    if nuevas:
        narrativas.revectorizar(n)
    return len(nuevas)


def omitidos(arts: list[dict], elegidas: list[dict], fecha: dt.date, cortes: dict, bloque_de, cfg: dict | None = None) -> list[dict]:
    """Hechos muy hablados que no están en `elegidas`. `cortes`: tamaño de la narrativa más chica de cada bloque."""
    cfg = BASE | (cfg if cfg is not None else ajustes().get("vigia") or {})
    piso = max(cfg["min_medios"], min(cortes.values(), default=0))
    salida = []
    for h in en_alza(arts, fecha, piso, cfg):
        if h["tema"] in cfg["temas_fuera"] or h["medios"] < max(cfg["min_medios"], cortes.get(bloque_de(h), 0)):
            continue
        h["cubierto"] = round(parte_cubierta(h, elegidas), 2)
        if h["cubierto"] < cfg["cubierto"]:
            salida.append(h)
    return sorted(salida, key=lambda h: -h["medios"])


def como_candidata(h: dict) -> dict:
    """El hecho con la forma de una narrativa, para que pase por la misma revisión que las demás."""
    n = {"id": f"{h['tema'][:4]}-v{hashlib.sha1('|'.join(sorted(h['propias'][:6])).encode()).hexdigest()[:11]}",
         "palabras": [h["terminos"][0], *h["propias"]][:8], "central": h["central"], "tema": h["tema"],
         "articulos": list(h["articulos"]), "articulos_previos": [], "_vec": None, "centro": None, "del_vigia": True}
    narrativas.revectorizar(n)
    return n


def resumen(h: dict, motivo: str) -> dict:
    """Lo que se guarda de un hecho. El repositorio es público y el texto de Instagram se guarda cifrado: el ejemplo es
    siempre un titular de otro canal (vacío si no hay ninguno)."""
    claves = set(h["propias"])
    publicos = [a for a in h["articulos"] if a.get("canal") != "instagram"]
    ejemplo = max(publicos, key=lambda a: (len(terminos(a["titulo"]) & claves), a["fecha"]))["titulo"] if publicos else ""
    return {"hecho": ejemplo[:140], "medios": h["medios"], "tema": h["tema"], "palabras": [h["terminos"][0], *h["propias"]][:6],
            "motivo": motivo}
