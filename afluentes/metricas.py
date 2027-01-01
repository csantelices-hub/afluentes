"""Calcula todo lo que muestra el dashboard a partir de narrativas y búsquedas.

Reglas (ver config/ajustes.yaml):
- Un nicho cuenta como alcanzado si al menos 2 fuentes distintas de su canasta
  mencionan la narrativa. Una fuente con nicho secundario suma 0,5 a ese nicho.
- Trascendió = cruza nichos y se busca. Cruza: alcanza `min_nichos` nichos de al menos `min_grupos` grupos distintos
  (masivo, vida cotidiana, identitario, político, referencia), y en al menos `min_nichos_con_voces` de ellos la publicó
  una voz propia del nicho (una organización o persona, no un medio). Se busca: en su día de más búsquedas de la
  semana se buscó al menos `min_busquedas` veces lo que se busca el término de referencia («horóscopo») un día normal.
- Confianza según cuántas fuentes distintas la mencionan.
- Intensidad: en la Fase 1 es la cobertura (cantidad de titulares). Desde la
  Fase 2 se suma la interacción observada en X.
"""
from __future__ import annotations

import re
import datetime as dt
import math
from collections import Counter, defaultdict

from . import eco
from .comun import ajustes, articulos_recientes, contiene, hoy, nichos, normalizar, temas_fijos
from .tendencias import REGIONES, pico_serie, resumen_serie, semanal

NOMBRE_REGION = dict(REGIONES)
REGION_POR_NOMBRE = {n: c for c, n in REGIONES} | {"Región Metropolitana": "CL-RM"}


def pesos_por_nicho(arts: list[dict]) -> dict[str, float]:
    """Suma de pesos de fuentes distintas por nicho (principal 1, secundario 0,5)."""
    fuentes = {}
    for a in arts:
        fuentes[a["fuente"]] = (a["nicho"], a.get("secundario"))
    peso = defaultdict(float)
    for principal, secundario in fuentes.values():
        peso[principal] += 1
        if secundario:
            peso[secundario] += 0.5
    return dict(peso)


def alcanzados(arts: list[dict], minimo) -> list[str]:
    """`minimo` es un número o un dict nicho -> mínimo de fuentes."""
    umbral = (lambda n: minimo.get(n, 2)) if isinstance(minimo, dict) else (lambda n: minimo)
    # «Medios generales» junta medios de todo tipo: que una noticia salga ahí no es que cruce a otra comunidad.
    fuera = set(ajustes().get("nichos_sin_alcance") or [])
    return sorted(n for n, p in pesos_por_nicho(arts).items() if p >= umbral(n) and n not in fuera)


def minimos_por_nicho(arts: list[dict], cfg: dict) -> dict[str, float]:
    """Fuentes necesarias para dar un nicho por alcanzado: al menos 2 y al menos una proporción de sus fuentes activas."""
    activas = Counter()
    for fuente, nicho in {(a["fuente"], a["nicho"]) for a in arts}:
        activas[nicho] += 1
    prop = cfg.get("min_proporcion_nicho", 0)
    propias = cfg.get("proporcion_por_nicho") or {}
    return {n: max(cfg["min_fuentes_por_nicho"], math.ceil(propias.get(n, prop) * c)) for n, c in activas.items()}


def confianza(n_fuentes: int, cfg: dict) -> str:
    if n_fuentes >= cfg["confianza"]["alta"]:
        return "Alta"
    if n_fuentes >= cfg["confianza"]["media"]:
        return "Media"
    return "Baja"


_MEDIOS: set[str] | None = None


def es_medio(fuente: str) -> bool:
    """Un medio publica noticias todos los días: su canal web trae en promedio 3 o más titulares por recolección.
    Las demás fuentes (organizaciones, personas, cuentas) son voces propias de su nicho."""
    global _MEDIOS
    if _MEDIOS is None:
        from .comun import DATOS, leer_json
        salud = leer_json(DATOS / "estado" / "salud_fuentes.json", {})
        _MEDIOS = {n for n, x in salud.items() if ((x.get("canales") or {}).get("web") or {}).get("promedio", 0) >= 3}
    return fuente in _MEDIOS


def cruce(arts: list[dict], reached: list[str]) -> dict:
    """Grupos de nichos alcanzados y nichos alcanzados donde habló al menos una voz propia (no un medio)."""
    info = nichos()
    grupos = sorted({info[n].get("grupo", n) for n in reached if n in info})
    con_voces = sorted({a["nicho"] for a in arts if a["nicho"] in reached and not es_medio(a["fuente"])})
    return {"grupos": grupos, "nichos_con_voces": con_voces}


def cuadrante(n_nichos: int, busq: int | None, cfg: dict, cr: dict | None = None) -> str:
    t = cfg["trasciende"]
    cruza = n_nichos >= t["min_nichos"]
    if cruza and cr is not None:
        cruza = (len(cr["grupos"]) >= t.get("min_grupos", 0)
                 and len(cr["nichos_con_voces"]) >= t.get("min_nichos_con_voces", 0))
    busca = (busq or 0) >= cfg["trasciende"]["min_busquedas"]
    if cruza and busca:
        return "trascendio"
    if cruza:
        return "conversa"
    if busca:
        return "busca"
    return "burbuja"


def aparicion(arts: list[dict], inicio: str) -> dict:
    """Qué se puede decir de dónde apareció primero, sin inventar un origen. `inicio`: primer día de la ventana.

    Antes el tablero mostraba siempre un «nicho de entrada»: el de la primera publicación encontrada. Pero esa primera
    suele ser de otro hecho parecido (el 31-dic-2026, la cifra de desempleo «entraba» por una columna del 26, cuatro
    días antes de que se publicara). Por eso una publicación suelta no basta: se cuenta desde el día en que
    ya la habían publicado 2 fuentes distintas. Cuentan todos los nichos, también «medios generales»: si un medio lo
    publicó antes, no apareció primero en otra parte. Las fechas no tienen hora. «primero» es solo una pista para abrir
    las publicaciones: el tablero no afirma un origen."""
    fuentes, nichos_vistos = set(), set()
    for dia in sorted({a["fecha"] for a in arts}):
        fuentes |= {a["fuente"] for a in arts if a["fecha"] == dia}
        nichos_vistos |= {a["nicho"] for a in arts if a["fecha"] == dia}
        if len(fuentes) >= 2:
            break
    else:
        return {"estado": "sin_dato", "fecha": None, "nichos": []}
    estado = ("ya_circulaba" if dia <= inicio else "varios" if len(nichos_vistos) > 1
              else "un_nicho" if len({a["nicho"] for a in arts}) == 1 else "primero")
    return {"estado": estado, "fecha": dia, "nichos": sorted(nichos_vistos)}


def recorrido(arts: list[dict], reached: list[str]) -> list[dict]:
    """Día en que la narrativa apareció en cada nicho alcanzado. No muestra que haya pasado de uno a otro."""
    primero = {}
    for a in sorted(arts, key=lambda a: a["fecha"]):
        primero.setdefault(a["nicho"], a["fecha"])
    pasos = [{"nicho": n, "fecha": primero[n]} for n in reached if n in primero]
    return sorted(pasos, key=lambda p: p["fecha"])


def _palabras(t: str) -> set[str]:
    return {w for w in re.sub(r"[^a-z0-9ñ ]", " ", normalizar(t)).split() if len(w) >= 4}


def muestra_titulares(arts: list[dict], k: int = 5, referencia: str = "") -> list[dict]:
    """Un titular por fuente, empezando por nichos distintos. Con `referencia` (nombre y resumen de la narrativa),
    primero los titulares que más palabras comparten con ella: los que respaldan lo que dice el resumen. Sin los de
    Instagram: su texto no se publica (se cuentan igual, y el tablero enlaza a las cuentas principales)."""
    arts = [a for a in arts if _canal(a) != "instagram"]
    ref = _palabras(referencia) if referencia else set()
    orden = sorted(arts, key=lambda a: (len(ref & _palabras(a["titulo"])), a["fecha"]), reverse=True)
    vistos_f, vistos_n, salida = set(), set(), []
    for ronda in (0, 1):
        for a in orden:
            if a["fuente"] in vistos_f or (ronda == 0 and a["nicho"] in vistos_n):
                continue
            vistos_f.add(a["fuente"])
            vistos_n.add(a["nicho"])
            salida.append({"titulo": a["titulo"], "enlace": a["enlace"], "fuente": a["fuente"], "nicho": a["nicho"],
                           "fecha": a["fecha"], "canal": _canal(a), "interacciones": a.get("interacciones")})
            if len(salida) == k:
                return salida
    return salida


def cuentas_principales(arts: list[dict], k: int = 4) -> list[dict]:
    """Cuentas públicas de las canastas con más interacción en Instagram sobre la narrativa."""
    por = {}
    for a in arts:
        if _canal(a) != "instagram":
            continue
        c = por.setdefault(a["fuente"], {"fuente": a["fuente"], "nicho": a["nicho"], "interacciones": 0, "posts": 0, "enlace": a["enlace"], "_max": -1})
        i = a.get("interacciones") or 0
        c["interacciones"] += i
        c["posts"] += 1
        if i > c["_max"]:
            c["_max"], c["enlace"] = i, a["enlace"]
    top = sorted(por.values(), key=lambda c: -c["interacciones"])[:k]
    return [{x: v for x, v in c.items() if x != "_max"} for c in top]


def tendencia(nn: int, nn_prev: int, b: float | None, b_prev: float | None, nueva: bool) -> str:
    """Sube o baja según los nichos alcanzados; si no cambian, según las búsquedas (que se doblen o se reduzcan
    a la mitad). Antes se sumaban nichos y búsquedas en una sola cifra, mezclando escalas distintas."""
    if nueva:
        return "Nueva"
    if nn - nn_prev >= 1:
        return "Sube"
    if nn - nn_prev <= -1:
        return "Baja"
    if b and b_prev:
        if b >= 2 * b_prev:
            return "Sube"
        if b <= b_prev / 2:
            return "Baja"
    return "Estable"


def _canal(a: dict) -> str:
    c = a.get("canal") or "web"
    return c if c in ("instagram", "youtube") else "web"


def regiones_de(trend: dict | None) -> dict[str, int]:
    regs = (trend or {}).get("regiones") or {}
    return {NOMBRE_REGION[c]: v for c, v in regs.items() if c in NOMBRE_REGION}


def medios_regionales(arts: list[dict]) -> dict[str, int]:
    return dict(Counter(a["region"] for a in arts if a.get("region")))


def calcular_narrativas(narrativas: list[dict], trends: dict, cfg: dict, minimo=None, panel: set | None = None,
                        fecha: dt.date | None = None, base_eco: dict | None = None) -> list[dict]:
    """`fecha`: día de la corrida. `base_eco`: lo normal de cada cuenta de Instagram (eco.preparar). `panel`: las (fuente, canal) que publicaron las dos semanas, si la comparación con la semana anterior pasó el
    control (comparacion.confiable). Sin panel, no se informa tendencia ni posición de la semana anterior."""
    minimo = minimo or cfg["min_fuentes_por_nicho"]
    en_panel = (lambda xs: [a for a in xs if (a["fuente"], a.get("canal") or "?") in panel]) if panel is not None else None
    inicio = ((fecha or hoy()) - dt.timedelta(days=cfg.get("ventana_dias", 7) - 1)).isoformat()
    salida = []
    for n in narrativas:
        arts, prev = n["articulos"], n.get("articulos_previos", [])
        reached = alcanzados(arts, minimo)
        tr = trends.get(n.get("busqueda", ""))
        rs = pico_serie((tr or {}).get("serie") or [], cfg["trasciende"].get("max_busquedas", 20), (tr or {}).get("ancla"),
                        cfg["trasciende"].get("min_volumen", 0.1), cfg["trasciende"].get("piso_busquedas", 0.05))
        b, b_prev = rs["indice"], rs["anterior"]
        fuentes = sorted({a["fuente"] for a in arts})
        nueva = len({a["fuente"] for a in prev}) < 2
        comparable = en_panel is not None
        if comparable:  # alcance de las dos semanas medido solo con las fuentes del panel
            prev_p = en_panel(prev)
            alc_a, alc_p = alcanzados(en_panel(arts), minimo), alcanzados(prev_p, minimo)
        salida.append({
            # «nombre» es el título fijo entre días (continuidad.py); «hoy», el nombre concreto que le puso la IA hoy.
            "id": n["id"], "nombre": n.get("titulo") or n.get("nombre") or n["id"], "hoy": n.get("nombre") or "",
            "id_estable": n.get("id_estable", ""), "desde": n.get("desde", ""), "dias_activa": n.get("dias_activa"),
            "volvio_de": n.get("volvio_de", ""),
            "resumen": n.get("resumen", ""), "caso": n.get("caso", ""),
            "busqueda": n.get("busqueda", ""), "marco": n.get("marco", ""), "clasificado_por": n.get("por", ""),
            "palabras": n["palabras"][:6],
            "nichos": reached, "n_nichos": len(reached),
            "nichos_mencion": sorted({a["nicho"] for a in arts}),
            "nichos_previos": len(alc_p) if comparable else None,
            "busquedas": b, "busquedas_previas": b_prev, "busquedas_nuevo": rs["nuevo"], "busquedas_alza": rs["alza"],
            "sin_volumen": rs["sin_volumen"], "busquedas_viejas": bool((tr or {}).get("viejo")),
            "intensidad": len(arts), "intensidad_previa": len(prev),
            "interacciones": sum(a.get("interacciones") or 0 for a in arts),
            "interacciones_previas": sum(a.get("interacciones") or 0 for a in prev),
            "vistas": sum(a.get("vistas") or 0 for a in arts),
            "canales": dict(Counter(_canal(a) for a in arts)),
            "cuentas": cuentas_principales(arts),
            "fuentes": len(fuentes), "lista_fuentes": fuentes, "confianza": confianza(len(fuentes), cfg),
            "grupos": (cr := cruce(arts, reached))["grupos"], "nichos_con_voces": cr["nichos_con_voces"],
            "cuadrante": cuadrante(len(reached), b, cfg, cr),
            "cuadrante_previo": (cuadrante(len(alc_p), b_prev, cfg, cruce(prev_p, alc_p))
                                 if comparable and not nueva else None),
            "aparicion": aparicion(arts, inicio), "eco": eco.de_narrativa(arts, base_eco) if base_eco else None,
            "recorrido": recorrido(arts, reached),
            "nueva": nueva and comparable,
            "tendencia": tendencia(len(alc_a), len(alc_p), b, b_prev, nueva) if comparable else None,
            "regiones": regiones_de(tr), "medios_regionales": medios_regionales(arts),
            "titulares": muestra_titulares(arts, referencia=f"{n.get('nombre', '')} {n.get('resumen', '')}"), "_arts": arts,
        })
    ordenar(salida, cfg)
    return salida


def ordenar(narrativas: list[dict], cfg: dict) -> None:
    """Orden del tablero (decisión de Cata, 22-dic-2026): primero los temas de `temas_arriba` (medio ambiente y
    energía y minería), después el resto («otros temas»); dentro de cada bloque, de más a menos publicaciones y,
    a igualdad, más interacciones. Marca r["bloque"] = "arriba" u "otros". Las narrativas de un mismo caso van
    seguidas dentro de su bloque, en el lugar de la más grande del caso (Cata, 28-dic-2026)."""
    arriba = set(cfg.get("temas_arriba") or ["medio_ambiente", "energia_mineria"])
    for r in narrativas:
        r["bloque"] = "arriba" if r.get("tema") in arriba else "otros"
    propia = lambda r: (r.get("intensidad") or 0, r.get("interacciones") or 0)
    grupo = lambda r: (r["bloque"], r.get("caso") or r.get("id") or str(id(r)))
    mayor = {}
    for r in narrativas:
        mayor[grupo(r)] = max(mayor.get(grupo(r), (0, 0)), propia(r))
    narrativas.sort(key=lambda r: (r["bloque"] != "arriba", tuple(-v for v in mayor[grupo(r)]), grupo(r)[1],
                                   tuple(-v for v in propia(r))))


def calcular_temas(trends: dict, cfg: dict, hasta: dt.date, minimo=None) -> list[dict]:
    minimo = minimo or cfg["min_fuentes_por_nicho"]
    arts_8s = articulos_recientes(56, hasta)
    salida = []
    for t in temas_fijos():
        propios = [a for a in arts_8s if contiene(a["titulo"], t["palabras"] + [t["busqueda"]])]
        semanas = []
        for k in range(8, 0, -1):
            ini, fin = hasta - dt.timedelta(days=7 * k), hasta - dt.timedelta(days=7 * (k - 1))
            semanas.append(sum(1 for a in propios if ini < dt.date.fromisoformat(a["fecha"]) <= fin))
        esta = [a for a in propios if dt.date.fromisoformat(a["fecha"]) > hasta - dt.timedelta(days=7)]
        tr = trends.get(t["busqueda"]) or {}
        serie = tr.get("serie") or []
        rs = resumen_serie(serie)
        salida.append({
            "id": t["id"], "nombre": t["nombre"], "busqueda": t["busqueda"],
            "indice": rs["indice"], "anterior": rs["anterior"], "semanas_busqueda": semanal(serie),
            "semanas_titulares": semanas, "nichos": alcanzados(esta, minimo), "titulares": len(esta),
            "regiones": regiones_de(tr), "viejo": bool(tr.get("viejo")), "muestra": muestra_titulares(esta, 3),
        })
    return salida


def calcular_nichos(narr: list[dict], arts: list[dict], estado_fuentes: dict) -> list[dict]:
    caidas = {(c["nicho"], c["fuente"]) for c in estado_fuentes.get("fuentes_sin_datos", [])}
    salida = []
    for nid, nicho in nichos().items():
        canasta = list(nicho.get("fuentes") or [])
        activas = {a["fuente"] for a in arts if a["nicho"] == nid}
        temas = []
        for r in narr:
            menciones = sum(1 for a in r["_arts"] if a["nicho"] == nid or a.get("secundario") == nid)
            if menciones:
                temas.append({"id": r["id"], "nombre": r["nombre"], "marco": r["marco"], "menciones": menciones})
        temas.sort(key=lambda x: -x["menciones"])
        salida.append({
            "id": nid, "nombre": nicho["nombre"], "grupo": nicho.get("grupo", ""),
            "fuentes_canasta": len(canasta), "fuentes_activas": len(activas),
            "fuentes_caidas": sum(1 for f in canasta if (nid, f["nombre"]) in caidas),
            "titulares": sum(1 for a in arts if a["nicho"] == nid), "temas": temas[:5],
        })
    return salida


def fuentes_puente(narr: list[dict], cfg: dict) -> list[dict]:
    """Fuentes que publicaron temprano (el primer o segundo día) en varias narrativas que luego cruzaron muchos
    nichos. Antes se contaba cualquier fuente que apareciera, y salían siempre los medios grandes, que publican de
    todo; ahora cuenta haber estado al comienzo, y los medios generales quedan fuera."""
    cuenta, nicho_de = Counter(), {}
    for r in narr:
        if r["n_nichos"] < cfg["trasciende"]["min_nichos"] or not r["_arts"]:
            continue
        inicio = min(a["fecha"] for a in r["_arts"])
        tope = (dt.date.fromisoformat(inicio) + dt.timedelta(days=1)).isoformat()
        tempranas = {a["fuente"]: a["nicho"] for a in r["_arts"] if a["fecha"] <= tope and a["nicho"] != "medios"}
        nicho_de.update(tempranas)
        cuenta.update(tempranas.keys())
    return [{"fuente": f, "nicho": nicho_de[f], "narrativas": c} for f, c in cuenta.most_common(8) if c >= 2]


def brechas(narr: list[dict]) -> dict:
    afuera = [r["nombre"] for r in narr if r["n_nichos"] >= 4 and "ambientalismo" not in r["nichos_mencion"]]
    adentro = [r["nombre"] for r in narr if "ambientalismo" in r["nichos"] and r["n_nichos"] <= 2]
    return {"afuera": afuera[:5], "adentro": adentro[:5]}


def cuenta_propia(propia: dict | None, narr: list[dict]) -> dict | None:
    """Resume la cuenta propia de Instagram y conecta cada publicación con temas fijos y narrativas."""
    if not propia:
        return None
    temas = temas_fijos()
    posts = []
    for p in propia.get("posts", []):
        texto = p.get("caption") or p.get("texto", "")
        tema = next((t["nombre"] for t in temas if contiene(texto, t["palabras"] + [t["busqueda"]])), None)
        narrativa = next((r["nombre"] for r in narr if sum(contiene(texto, [w]) for w in r["palabras"][:5]) >= 2), None)
        inter = p.get("total_interactions")
        if inter is None:
            inter = (p.get("me_gusta") or 0) + (p.get("comentarios") or 0)
        posts.append({k: p.get(k) for k in ("texto", "enlace", "fecha", "tipo", "reach", "saved", "shares")}
                     | {"interacciones": inter, "tema": tema, "narrativa": narrativa})
    posts.sort(key=lambda p: -(p["interacciones"] or 0))

    def pct(d: dict) -> dict:
        tot = sum(d.values()) or 1
        return {k: round(100 * v / tot) for k, v in d.items()}

    return {"fecha": propia.get("fecha"), "usuario": propia.get("usuario"), "seguidores": propia.get("seguidores"),
            "metricas": propia.get("metricas", {}), "edad": pct(propia.get("edad") or {}),
            "genero": pct(propia.get("genero") or {}), "posts": posts[:8]}
