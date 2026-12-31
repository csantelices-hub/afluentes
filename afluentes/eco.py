"""Eco de una narrativa en Instagram: cuánto reaccionó la gente frente a lo que cada cuenta recibe normalmente.

Por qué: el tablero sumaba las interacciones, y esa suma muestra sobre todo quién es grande. El 31-dic-2026, en 13 de 18
narrativas una sola cuenta aportaba más de la mitad del total.

Cómo (la idea es la de CrowdTangle, la herramienta que tuvo Meta: comparar cada publicación con las anteriores de la
misma cuenta):
1. Lo normal de una cuenta es la mediana de lo que recibieron sus publicaciones de las 4 semanas previas a la ventana.
   Con pocas publicaciones no se calcula («referencia insuficiente»).
2. Cada publicación se divide por lo normal de su cuenta y después por lo que recibió, en promedio, el resto de las
   cuentas ese mismo día. Lo segundo corrige dos cosas: que las recientes llevan menos horas juntando reacciones, y que
   hay semanas en que todo recibe más o menos (en Navidad de 2026, cerca de 1,5 veces lo habitual).
3. Cada cuenta vale uno: el eco de la narrativa es la mediana entre sus cuentas, no la suma.
4. Se dice «más» o «menos» de lo habitual solo si no sale por azar: se sortean otras publicaciones de las mismas
   cuentas en la misma semana y se mira entre qué valores cae el 95 % de los sorteos.

No dice cuánta gente lo vio, si está de acuerdo ni si las reacciones son auténticas. Las publicaciones de hoy no se miden:
llevan muy pocas horas.
"""
from __future__ import annotations

import datetime as dt
import random
from collections import defaultdict
from statistics import median

from .comun import ajustes, articulos_recientes

SORTEOS = 1000
CUENTAS_POR_DIA = 20  # con menos cuentas no se sabe cuánto se reaccionó en general ese día: no se mide


def _de_instagram(arts: list[dict]) -> list[dict]:
    """Publicaciones de Instagram con el dato de reacciones. Si la cuenta oculta los «me gusta» no hay dato, y «sin
    dato» no es cero."""
    return [a for a in arts if a.get("canal") == "instagram" and a.get("interacciones") is not None]


def _una_por_cuenta(pares) -> float:
    """Mediana entre cuentas de la mediana de cada cuenta: una que publica veinte veces pesa lo mismo que las demás."""
    por = defaultdict(list)
    for fuente, valor in pares:
        por[fuente].append(valor)
    return median(median(v) for v in por.values())


def preparar(fecha: dt.date, historia: list[dict] | None = None) -> dict:
    """Lo normal de cada cuenta, el nivel general de cada día y las publicaciones de la semana ya comparadas."""
    cfg = ajustes()
    e, ventana = cfg["eco"], cfg["ventana_dias"]
    inicio = (fecha - dt.timedelta(days=ventana - 1)).isoformat()
    if historia is None:
        historia = articulos_recientes(ventana + e["dias_referencia"], fecha)
    antes, semana = defaultdict(list), []
    for a in _de_instagram(historia):
        if a["fecha"] < inicio:
            antes[a["fuente"]].append(a["interacciones"])
        elif a["fecha"] < fecha.isoformat():
            semana.append(a)
    normal = {f: m for f, v in antes.items() if len(v) >= e["min_publicaciones"] and (m := median(v)) >= e["min_reacciones"]}
    por_dia = defaultdict(list)
    for a in semana:
        if a["fuente"] in normal:
            por_dia[a["fecha"]].append((a["fuente"], a["interacciones"] / normal[a["fuente"]]))
    nivel = {d: n for d, v in por_dia.items() if len({f for f, _ in v}) >= CUENTAS_POR_DIA and (n := _una_por_cuenta(v)) > 0}
    base = {"normal": normal, "nivel": nivel, "semana": defaultdict(list)}
    for a in semana:
        if (v := _publicacion(a, base)) is not None:
            base["semana"][a["fuente"]].append(v)
    return base


def _publicacion(a: dict, base: dict) -> float | None:
    """Eco de una publicación (1 = lo habitual), o None si no se puede medir."""
    if a["fuente"] not in base["normal"] or a["fecha"] not in base["nivel"]:
        return None
    return a["interacciones"] / base["normal"][a["fuente"]] / base["nivel"][a["fecha"]]


def _azar(cuantas: dict[str, int], base: dict) -> tuple[float, float]:
    """Entre qué valores cae el 95 % de los sorteos: las mismas cuentas, con otras publicaciones suyas de la semana."""
    rng = random.Random(20261231)  # siempre el mismo sorteo: con los mismos datos, el mismo resultado
    salen = sorted(median(median(rng.sample(base["semana"][f], min(k, len(base["semana"][f])))) for f, k in cuantas.items())
                   for _ in range(SORTEOS))
    return salen[int(0.025 * SORTEOS)], salen[int(0.975 * SORTEOS) - 1]


def de_narrativa(arts: list[dict], base: dict) -> dict:
    """{estado, valor, lectura, cuentas, medidas, mayor}. `mayor`: la cuenta que más aporta y qué parte del total pone."""
    ig = _de_instagram(arts)
    if not ig:
        return {"estado": "sin_instagram"}
    suma = defaultdict(int)
    for a in ig:
        suma[a["fuente"]] += a["interacciones"]
    total = sum(suma.values())
    fuente, mas = max(sorted(suma.items()), key=lambda x: x[1])
    salida = {"cuentas": len(suma), "mayor": {"fuente": fuente, "parte": round(mas / total, 2)} if total else None}
    ecos = defaultdict(list)
    for a in ig:
        if (v := _publicacion(a, base)) is not None:
            ecos[a["fuente"]].append(v)
    salida["medidas"] = len(ecos)
    if len(ecos) < ajustes()["eco"]["min_cuentas"]:
        return salida | {"estado": "pocas_cuentas"}
    valor = median(median(v) for v in ecos.values())
    bajo, alto = _azar({f: len(v) for f, v in ecos.items()}, base)
    lectura = "mas" if valor > max(1, alto) else "menos" if valor < min(1, bajo) else "habitual"
    return salida | {"estado": "medido", "valor": round(valor, 1 if valor >= 1 else 2), "lectura": lectura,
                     "azar": [round(bajo, 2), round(alto, 2)]}
