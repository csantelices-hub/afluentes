"""Qué narrativas se muestran: candidatas por bloque, revisión de la IA, uniones, relleno y complemento.

Lo usan la corrida diaria (main.py) y la acción «Diagnóstico IA» (herramientas/diagnostico_ia.py), para que el
diagnóstico muestre exactamente lo que haría la corrida.

Bloques (Cata, 28-dic-2026): medio ambiente y energía y minería («arriba») tienen sus propios cupos y no compiten por
tamaño con los demás temas. Antes, con 12 en total, el caso Mapocho partido por hecho ocupaba los cupos y quedaban
fuera los deshielos (11 fuentes) o el tranque de relaves (22).
"""
from __future__ import annotations

from collections import Counter

from . import marcos, narrativas
from .comun import log


def _fuentes(n: dict) -> int:
    return len({a["fuente"] for a in n["articulos"]})


def bloques(cfg: dict) -> tuple[set, dict]:
    """Temas del bloque de arriba y cupos de cada bloque. Sin `max_narrativas_bloque`, un solo bloque con
    max_narrativas (como antes)."""
    arriba = set(cfg.get("temas_arriba") or ["medio_ambiente", "energia_mineria"])
    cupos = cfg.get("max_narrativas_bloque") or {"arriba": cfg["max_narrativas"], "otros": 0}
    return arriba, cupos


def bloque(n: dict, arriba: set) -> str:
    return "arriba" if n.get("tema") in arriba else "otros"


def _candidatas(pool: list[dict], cuantas: dict, cfg: dict, arriba: set, usados: dict | None = None) -> list[dict]:
    """Candidatas de cada bloque, de mayor a menor número de fuentes, con los topes por tema. Si no hay bloques
    (otros = 0), todo compite junto como antes."""
    topes, tope = cfg.get("narrativas_tope_tema"), cfg.get("narrativas_tope", 3)
    if not cuantas.get("otros"):
        return narrativas.candidatas(pool, cuantas.get("arriba", 0), topes, tope, usados) if cuantas.get("arriba") else []
    salida = []
    for b, k in cuantas.items():
        if k > 0:
            salida += narrativas.candidatas([n for n in pool if bloque(n, arriba) == b], k, topes, tope, usados)
    return salida


def _cortar(top: list[dict], cupos: dict, arriba: set) -> list[dict]:
    """Las más grandes de cada bloque, hasta su cupo (sin bloques: las más grandes hasta max_narrativas)."""
    if not cupos.get("otros"):
        return top[: cupos["arriba"]]
    cuenta, salida = Counter(), []
    for n in top:
        b = bloque(n, arriba)
        if cuenta[b] < cupos.get(b, 0):
            cuenta[b] += 1
            salida.append(n)
    return salida


def elegir(todas: list[dict], previos: list[dict], cfg: dict) -> dict:
    """Devuelve {"top", "candidatas", "uso", "uniones", "confirmadas"}. `top` ya viene ordenada por fuentes y cortada
    a los cupos de cada bloque; `confirmadas` es cuántas quedaron antes del corte."""
    arriba, cupos = bloques(cfg)
    extra = cfg.get("narrativas_extra_bloque") or {"arriba": cfg.get("narrativas_extra", 8), "otros": 0}
    # Se revisan algunas de más: la IA descarta las que son mezclas sin una noticia común.
    candidatas = _candidatas(todas, {b: cupos.get(b, 0) + extra.get(b, 0) for b in cupos}, cfg, arriba)
    uso = marcos.clasificar(candidatas)
    sobrantes = uso.pop("sobrantes", [])
    uniones = []
    top = marcos.unir_repetidas([n for n in candidatas if not n.get("descartar")], uniones)

    # Si al unir repetidas o descartar mezclas quedaron menos de las que se muestran, se revisan más: las siguientes
    # candidatas y los grupos que se forman con lo que la IA sacó de los grupos revisados (el 24-dic quedaron 9
    # porque el Mapocho llegó partido en 6). Como máximo narrativas_relleno llamadas más, repartidas entre bloques.
    def faltan(lista):
        if not cupos.get("otros"):
            return {"arriba": cupos["arriba"] - len(lista)}
        return {b: cupos[b] - sum(1 for n in lista if bloque(n, arriba) == b) for b in cupos}
    falta = {b: f for b, f in faltan(top).items() if f > 0}
    revisadas = {id(n) for n in candidatas}
    if falta:
        pool = [n for n in todas if id(n) not in revisadas] + narrativas.reagrupar(sobrantes, previos)
        pool.sort(key=_fuentes, reverse=True)
        # Solo historias distintas de las que ya quedaron: una parecida (similitud ≥ union_contenido.dudar) terminaría
        # unida a una de ellas y no llena nada (el 25-dic, 5 de 7 candidatas de relleno eran otra vez el Mapocho).
        pool = pool[:80]
        if top and pool:
            S = marcos.similitud_contenido(top + pool)[len(top):, :len(top)]
            dudar = (cfg.get("union_contenido") or {}).get("dudar", 0.15)
            pool = [n for n, fila in zip(pool, S) if fila.max() < dudar]
        # Los cupos por tema cuentan lo que quedó (el Mapocho en 6 grupos ya unidos ocupa uno, así entra El Niño),
        # salvo en los temas con cupo chico (otros, deporte…), donde cuenta todo lo revisado para no gastar en mezclas.
        topes = cfg.get("narrativas_tope_tema") or {}
        usados = Counter(n.get("tema") for n in top)
        for t, cupo in topes.items():
            if cupo <= 2:
                usados[t] = max(usados[t], sum(1 for n in candidatas if n.get("tema") == t))
        presupuesto, cuantas = cfg.get("narrativas_relleno", 8), {}
        for b in ("arriba", "otros"):
            if b in falta:
                cuantas[b] = min(presupuesto, falta[b] + 3)
                presupuesto -= cuantas[b]
        extra_cand = _candidatas(pool, cuantas, cfg, arriba, usados)
        if extra_cand:
            uso_extra = marcos.clasificar(extra_cand)
            uso_extra.pop("sobrantes", None)
            for k, v in uso_extra.items():
                if k == "detalle":
                    uso.setdefault("detalle", []).extend(v)
                elif isinstance(v, int):
                    uso[k] = uso.get(k, 0) + v
            candidatas = candidatas + extra_cand
            revisadas |= {id(n) for n in extra_cand}
            top = marcos.unir_repetidas(top + [n for n in extra_cand if not n.get("descartar")], uniones,
                                        distintas=len(top))
            log.info("Faltaban %s narrativas: se revisaron %s candidatas más; quedan %s", falta, len(extra_cand), len(top))

    top = completar(top, [n for n in todas if id(n) not in revisadas], cfg, uniones)
    # El tema que fijó el equipo manda sobre el de la mayoría de los titulares (y decide el bloque).
    for n in top:
        t = marcos.tema_del_equipo(n.get("nombre") or "")
        if t:
            n["tema"] = t
    # La comparación con la semana anterior se hace con los grupos ya limpios (antes se hacía con los grupos crudos).
    narrativas.semana_anterior(top, previos)
    top.sort(key=_fuentes, reverse=True)
    confirmadas = len(top)
    top = _cortar(top, cupos, arriba)
    return {"top": top, "candidatas": candidatas, "uso": uso, "uniones": uniones, "confirmadas": confirmadas}


def completar(top: list[dict], pool: list[dict], cfg: dict, uniones: list) -> list[dict]:
    """Suma a cada narrativa los grupos chicos que la completan y que no llegaron a ser candidatas (Cata, 28-dic-2026:
    las reacciones y declaraciones, los seguimientos, la prevención de salud por el calor, los agricultores afectados
    por el derrame). Se ofrecen a la IA los grupos más parecidos a alguna narrativa (similitud ≥ union_contenido.dudar),
    hasta `completar_max`; la IA dice la relación y solo se suman los que van juntos. Los que no se suman a ninguna no
    quedan. Cada suma queda en el registro de uniones («completó»)."""
    maximo = cfg.get("completar_max", 0)
    if not (top and pool and maximo):
        return top
    dudar = (cfg.get("union_contenido") or {}).get("dudar", 0.15)
    desde = cfg.get("dividir_grupos_desde", 40)
    pool = [n for n in pool if _fuentes(n) < desde]
    if not pool:
        return top
    S = marcos.similitud_contenido(top + pool)[len(top):, :len(top)]
    cerca = sorted(((fila.max(), k) for k, fila in enumerate(S) if fila.max() >= dudar), reverse=True)[:maximo]
    if not cerca:
        return top
    nuevos = [pool[k] for _, k in cerca]
    for n in nuevos:
        n.pop("nombre", None)  # sin nombre: nunca le ponen el nombre a la narrativa a la que se suman
    antes = len(uniones)
    salida = marcos.unir_repetidas(top + nuevos, uniones, distintas=len(top), solo_sumar=True)
    sumados = 0
    for u in uniones[antes:]:
        if u.get("por") in ("ia", "contenido"):
            u["por"] = "completó (" + u["por"] + ")"
            sumados += 1
    log.info("Completar narrativas: %s grupos chicos ofrecidos a la IA, %s sumados", len(nuevos), sumados)
    return salida
