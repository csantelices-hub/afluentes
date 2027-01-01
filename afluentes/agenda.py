"""Temas de agenda: de qué habla cada nicho y cómo se reparte entre derecha e izquierda.

Cada publicación recibe un tema de config/agenda.yaml. Con la clave de la API
de Claude se clasifica con IA, en lotes y una sola vez por publicación (queda
guardado en data/agenda/); sin clave, por palabras clave.

Para cada tema se calcula:
- su peso en cada nicho: qué parte de lo que publicó el nicho en la semana es de ese tema;
- el cambio respecto de la semana anterior;
- la inclinación política: si pesa más en la derecha o en la izquierda digital
  (−1 = solo izquierda, +1 = solo derecha, 0 = igual en ambas);
- titulares de ejemplo de cada lado, para comparar cómo lo cuenta cada uno.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from collections import Counter, defaultdict

from .comun import DATOS, ajustes, correcciones, extraer_json, preguntar_claude, articulos_recientes, escribir_json, leer_json, leer_yaml, log, normalizar

OTROS = "otros"


def temas() -> list[dict]:
    return leer_yaml("agenda.yaml")["temas"]


def nombres() -> dict[str, str]:
    return {t["id"]: t["nombre"] for t in temas()} | {OTROS: "Otros temas"}


_PALABRAS: list[tuple[str, list[str]]] | None = None


def por_palabras(titulo: str) -> str:
    """El tema con más palabras clave presentes en el titular; 'otros' si ninguna."""
    global _PALABRAS
    if _PALABRAS is None:
        _PALABRAS = [(t["id"], [f" {normalizar(p)} " for p in t["palabras"]]) for t in temas()]
    texto = " " + re.sub(r"[^a-z0-9ñ ]", " ", normalizar(titulo)) + " "
    mejor, puntos = OTROS, 0
    for tid, palabras in _PALABRAS:
        n = sum(1 for p in palabras if p in texto)
        if n > puntos:
            mejor, puntos = tid, n
    return mejor


def _clave(a: dict) -> str:
    return a.get("enlace") or f"{a['fuente']}|{a['titulo']}"


def _clave_titulo(a: dict) -> str:
    """El titular normalizado: dos publicaciones con el mismo titular llevan el mismo tema."""
    return " ".join(normalizar(a.get("titulo") or "").split())[:150]


def _ruta_cache(fecha: str):
    return DATOS / "agenda" / f"{fecha}.json"


# Versión del prompt de temas. Cada clasificación guardada lleva la versión con que se hizo: al cambiar el
# prompt, las antiguas se vuelven a clasificar de a poco (primero las más recientes) y nunca se mezclan sin saberlo.
VERSION_TEMAS = 6
# Qué temas tocó cada cambio del prompt (None: todos). Una clasificación guardada se rehace solo si un cambio
# posterior a su versión tocó su tema: la versión 4 (bonos y ayudas del Estado van en economía) no obliga a
# reclasificar las 80 mil publicaciones, solo las de economía y trabajo.
CAMBIOS_TEMAS = {2: None, 3: None, 4: {"economia", "trabajo_pensiones"},
                 5: {"seguridad", "vivienda_ciudad"},  # 5: los accidentes de tránsito van en vivienda_ciudad (Cata, 23-dic-2026)
                 6: {"deporte_espectaculos", "otros", "economia"}}  # 6: tema nuevo estilo_vida (Cata, 28-dic-2026)


def _vieja(tema: str, version: int) -> bool:
    return any(t is None or tema in t for v, t in CAMBIOS_TEMAS.items() if v > version)


def _instrucciones_temas() -> str:
    """Lo fijo del prompt de temas (definiciones y casos corregidos): se manda como instrucciones con caché."""
    defs = "\n".join(f"- {t['id']}: {t['nombre']}. {t.get('definicion', '')}" for t in temas())
    c = correcciones()
    ej = [e for e in c["ejemplos"] if str(e.get("decision", "")).startswith("tema:")]
    casos = ("\n\nCasos ya corregidos por el equipo (aplica el mismo criterio a titulares parecidos):\n" +
             "\n".join(f"- «{e['narrativa']}» → {e['decision'][5:].split('+')[0].strip()}" + (f" ({e['motivo']})" if e.get("motivo") else "")
                       for e in ej)) if ej else ""
    if c.get("criterios_tema"):
        casos = "\n\nCriterios del equipo:\n" + "\n".join(f"- {x}" for x in c["criterios_tema"]) + casos
    return ("Clasifica cada titular chileno en UN tema de agenda, según el asunto principal del titular (no según quién "
            "habla ni dónde ocurre). Temas:\n" + defs + f"\n- {OTROS}: saludos, avisos, publicidad o cualquier cosa que no "
            "calce en los anteriores." + casos + "\n\nSi dudas de verdad entre dos temas o el titular no se entiende, agrega «?» al final "
            "del id (por ejemplo \"salud?\").\n\nResponde solo con un objeto JSON {\"número\": \"id_del_tema\"} para todos los "
            "titulares que te mande.")


def _prompt_temas(lote: list[dict]) -> str:
    """Lo que cambia en cada llamada: los titulares numerados, y el recordatorio del formato (sin él, a veces la IA
    respondía en texto y el lote se perdía: un lote por corrida el 24 y 25-dic-2026)."""
    return ("\n".join(f"{i}. {a['titulo'][:200]}" for i, a in enumerate(lote)) +
            f"\n\nResponde solo con el objeto JSON {{\"número\": \"id_del_tema\"}} para los {len(lote)} titulares, sin texto antes ni después.")


def _con_claude(lote: list[dict]) -> list[tuple[str, bool]]:
    """(tema, duda) de cada titular del lote."""
    validos = {t["id"] for t in temas()} | {OTROS}
    texto = preguntar_claude("agenda", _prompt_temas(lote), 45 * len(lote) + 100, sistema=_instrucciones_temas())
    res = extraer_json(texto)
    salida = []
    for i, a in enumerate(lote):
        v = str(res.get(str(i)) or "").strip()
        duda = v.endswith("?")
        v = v.rstrip("?").strip()
        salida.append((v, duda) if v in validos else (por_palabras(a["titulo"]), True))
    return salida


# Temas que se unieron a otro: lo guardado con el id viejo se lee con el nuevo, sin volver a clasificar (Cata,
# 29-dic-2026: trabajo y pensiones se une a economía; bonos, reajustes y sueldos se confundían entre los dos).
TEMAS_UNIDOS = {"trabajo_pensiones": "economia"}


def unido(tema: str | None) -> str | None:
    return TEMAS_UNIDOS.get(tema, tema)


def _leer_guardado(g) -> tuple[str, bool, int] | None:
    """Lo guardado en la caché: un id (versión 1) o {"t": id, "d": duda, "v": versión}."""
    if not g:
        return None
    if isinstance(g, str):
        return unido(g), False, 1
    return unido(g.get("t")), bool(g.get("d")), int(g.get("v", 1))


DEFINICION_PUBLICO = (
    "Marca cada titular chileno como asunto público (1) o no (0). Asunto público: hechos o debates sobre decisiones, "
    "políticas, leyes, autoridades, instituciones o servicios públicos; delitos, justicia y seguridad; economía del país, "
    "empleo, precios y empresas cuando afectan a la gente; conflictos sociales o ambientales; derechos de grupos; "
    "prevención de desastres y emergencias. No es asunto público: deporte, espectáculos, farándula, cultura y panoramas, "
    "estilo de vida, salud como consejo personal, recetas, consumo y ofertas, pronóstico del tiempo sin emergencia, "
    "curiosidades y ciencia de divulgación, efemérides, religión devocional, programación de radio o TV."
)


def clasificar(arts: list[dict], con_ia: bool = True) -> dict:
    """Pone a.tema y a.tema_por en cada publicación. Devuelve cuántas se clasificaron con IA, caché y palabras."""
    cfg = ajustes()
    caches: dict[str, dict] = {}
    pendientes = []
    uso = Counter()
    viejas = []
    for a in arts:
        c = caches.get(a["fecha"])
        if c is None:  # ojo: setdefault(f, leer_json(...)) leía el archivo en CADA publicación (80 mil lecturas)
            c = caches[a["fecha"]] = leer_json(_ruta_cache(a["fecha"]), {})
        guardado = _leer_guardado(c.get(_clave(a)))
        if guardado:
            a["tema"], a["tema_duda"], a["tema_por"] = guardado[0], guardado[1], "ia"
            a["tema_version"] = guardado[2]
            uso["cache"] += 1
            if _vieja(guardado[0], guardado[2]):
                viejas.append(a)
        else:
            a["tema"], a["tema_duda"], a["tema_por"] = por_palabras(a["titulo"]), False, "palabras"
            pendientes.append(a)
    # Un titular, un tema: el mismo titular (de otra fuente o con otro enlace) toma el tema que ya tiene, en vez de
    # clasificarse de nuevo. Antes, 306 titulares idénticos quedaron con temas distintos en dos semanas.
    vigente = {}
    for a in arts:
        if a["tema_por"] == "ia" and not _vieja(a["tema"], a.get("tema_version", 1)):
            vigente.setdefault(_clave_titulo(a), (a["tema"], a["tema_duda"], a.get("tema_version", VERSION_TEMAS)))
    for a in list(pendientes):
        g = vigente.get(_clave_titulo(a))
        if g:
            a["tema"], a["tema_duda"], a["tema_por"], a["tema_version"] = g[0], g[1], "ia", g[2]
            caches[a["fecha"]][_clave(a)] = {"t": g[0], "d": g[1], "v": g[2]} if g[1] else {"t": g[0], "v": g[2]}
            uso["mismo_titular"] += 1
            pendientes.remove(a)
    if con_ia and os.environ.get("ANTHROPIC_API_KEY") and (pendientes or viejas):
        tam, maximo = cfg.get("agenda_lote_ia", 80), cfg.get("agenda_max_lotes_ia", 60)
        # Primero lo que no tiene tema, de lo más reciente a lo más antiguo; después lo clasificado con un prompt anterior.
        pendientes.sort(key=lambda a: a["fecha"], reverse=True)
        viejas.sort(key=lambda a: a["fecha"], reverse=True)
        # Cada titular distinto va una sola vez a la IA; su tema se copia a las demás publicaciones con ese titular.
        grupos: dict[str, list[dict]] = {}
        for a in pendientes + viejas:
            grupos.setdefault(_clave_titulo(a), []).append(a)
        cola = [g[0] for g in grupos.values()]
        fallas_seguidas = 0
        for i in range(0, min(len(cola), tam * maximo), tam):
            lote = cola[i:i + tam]
            temas_lote = None
            for intento in range(2):  # un JSON mal formado de vez en cuando: se reintenta una vez
                try:
                    temas_lote = _con_claude(lote)
                    break
                except Exception as exc:
                    log.warning("Claude no clasificó un lote de agenda (intento %s): %s", intento + 1, exc)
            if temas_lote is None:
                fallas_seguidas += 1
                if fallas_seguidas >= 3:  # algo más serio (créditos, límite): se deja para la próxima corrida
                    log.warning("Tres lotes seguidos sin clasificar: se detiene la clasificación con IA por hoy.")
                    break
                continue
            fallas_seguidas = 0
            for rep_, (tema, duda) in zip(lote, temas_lote):
                for a in grupos[_clave_titulo(rep_)]:
                    a["tema"], a["tema_duda"], a["tema_por"], a["tema_version"] = tema, duda, "ia", VERSION_TEMAS
                    caches[a["fecha"]][_clave(a)] = {"t": tema, "d": duda, "v": VERSION_TEMAS} if duda else {"t": tema, "v": VERSION_TEMAS}
                    uso["ia"] += 1
        for fecha, c in caches.items():
            if c:
                escribir_json(_ruta_cache(fecha), c)
    uso["palabras"] = sum(1 for a in arts if a["tema_por"] == "palabras")
    uso["dudosas"] = sum(1 for a in arts if a.get("tema_duda"))
    uso["version_vieja"] = sum(1 for a in arts if a["tema_por"] == "ia" and _vieja(a["tema"], a.get("tema_version", 1)))
    return dict(uso)


def _factor_fuente(arts: list[dict], pesos: dict | None = None) -> dict[int, float]:
    """Peso de cada publicación según cuánto publica su fuente (ajuste peso_fuente):
    - raiz (por defecto): cada fuente pesa la raíz cuadrada de lo que publica; un medio que publica 100 veces
      más que otro pesa 10 veces más, no 100. Así un solo medio no decide el resultado de un nicho.
    - plano: cada publicación pesa 1 (como antes).
    Con `pesos` (fuente -> peso), cada fuente pesa eso en total, sin importar cuánto publicó: lo usa la comparación
    con la semana anterior, para que una fuente pese lo mismo las dos semanas."""
    if pesos is not None:
        n = Counter(a["fuente"] for a in arts)
        return {id(a): pesos.get(a["fuente"], 0.0) / n[a["fuente"]] for a in arts}
    modo = ajustes().get("peso_fuente", "raiz")
    if modo == "plano":
        return {id(a): 1.0 for a in arts}
    n = Counter(a["fuente"] for a in arts)
    return {id(a): n[a["fuente"]] ** -0.5 for a in arts}


def _escala_tope(aporte: dict, tope: float) -> dict:
    """Para cada (nicho, fuente), cuánto se achica su aporte para que ninguna fuente pese más que `tope` de su
    nicho. Si el nicho tiene pocas fuentes, el tope sube a 1/fuentes (con 4 fuentes, nadie puede bajar de 25 %).
    Se repite porque al achicar una fuente baja el total y otra puede pasar el tope."""
    por_nicho = defaultdict(dict)
    for (nicho, fuente), w in aporte.items():
        por_nicho[nicho][fuente] = w
    escala = {}
    for nicho, ws in por_nicho.items():
        t = max(tope, 1 / len(ws))
        actual = dict(ws)
        for _ in range(20):
            total = sum(actual.values())
            sobre = {f for f, w in actual.items() if w > t * total * 1.0001}
            if not sobre:
                break
            resto = sum(w for f, w in actual.items() if f not in sobre)
            # cada fuente sobre el tope queda en t * total_nuevo, con total_nuevo = resto / (1 - t * len(sobre))
            nuevo = t * resto / max(1e-9, 1 - t * len(sobre))
            for f in sobre:
                actual[f] = nuevo
        for f, w in ws.items():
            escala[(nicho, f)] = actual[f] / w if w else 1.0
    return escala


def _pesos(arts: list[dict], sin_fuente: str | None = None, pesos: dict | None = None) -> tuple[dict, dict]:
    """(peso por nicho y tema, total por nicho). Una fuente con nicho secundario suma la mitad a ese nicho.
    Ninguna fuente pesa más que `tope_fuente` (ajustes) de su nicho."""
    arts = [a for a in arts if a["fuente"] != sin_fuente] if sin_fuente else arts
    factor = _factor_fuente(arts, pesos)
    aporte = Counter()
    for a in arts:
        for nicho, w in ((a["nicho"], 1.0), (a.get("secundario"), 0.5)):
            if nicho:
                aporte[(nicho, a["fuente"])] += w * factor[id(a)]
    tope = ajustes().get("tope_fuente")
    escala = _escala_tope(aporte, tope) if tope else {}
    cuenta, total = defaultdict(Counter), Counter()
    for a in arts:
        for nicho, w in ((a["nicho"], 1.0), (a.get("secundario"), 0.5)):
            if nicho:
                p = w * factor[id(a)] * escala.get((nicho, a["fuente"]), 1.0)
                cuenta[nicho][a.get("tema", OTROS)] += p
                total[nicho] += p
    return cuenta, total


def _inclinacion(cuenta, total, tid) -> float | None:
    der = 100 * cuenta["derecha"][tid] / total["derecha"] if total["derecha"] else 0
    izq = 100 * cuenta["izquierda"][tid] / total["izquierda"] if total["izquierda"] else 0
    return round((der - izq) / (der + izq), 2) if der + izq >= 1 else None


def _inclinacion_no_valida(arts: list[dict], tid: str, bruto: Counter) -> str:
    """Motivo por el que la inclinación de un tema no se muestra, o "" si se puede mostrar. Criterio de Cata
    (28-dic-2026): al menos 20 publicaciones del tema entre los dos lados, al menos 3 fuentes en cada lado y ninguna
    fuente con más del 25 % de lo que su lado publicó del tema (Radio Agricultura era el 65 % de toda la derecha)."""
    cfg = ajustes()
    if bruto[("derecha", tid)] + bruto[("izquierda", tid)] < cfg.get("inclinacion_min_publicaciones", 20):
        return "pocas publicaciones"
    for lado in ("derecha", "izquierda"):
        por_fuente = Counter(a["fuente"] for a in arts if a.get("nicho") == lado and a.get("tema") == tid)
        if len(por_fuente) < cfg.get("inclinacion_min_fuentes_lado", 3):
            return f"menos de {cfg.get('inclinacion_min_fuentes_lado', 3)} fuentes en {lado}"
        if not por_fuente:
            continue
        fuente, n = por_fuente.most_common(1)[0]
        tope = cfg.get("inclinacion_max_parte_fuente", 0.25)
        if n / sum(por_fuente.values()) > tope:
            return f"{fuente} es el {round(100 * n / sum(por_fuente.values()))} % de {lado}"
    return ""


def _fragiles(arts: list[dict], inclinaciones: dict) -> set[str]:
    """Temas cuya inclinación cambia de signo al quitar una sola de las 3 fuentes que más publican en
    derecha o izquierda: ese resultado depende de un medio, no del nicho."""
    salida = set()
    for lado in ("derecha", "izquierda"):
        grandes = [f for f, _ in Counter(a["fuente"] for a in arts if a["nicho"] == lado).most_common(3)]
        for fuente in grandes:
            c, t = _pesos(arts, sin_fuente=fuente)
            for tid, v in inclinaciones.items():
                w = _inclinacion(c, t, tid)
                if v is not None and w is not None and abs(v) >= 0.1 and (v > 0) != (w > 0):
                    salida.add(tid)
    return salida


def _ejemplos(arts: list[dict], nicho: str, tema: str, k: int = 3) -> list[dict]:
    """Titulares recientes de un lado sobre un tema, uno por fuente. Sin los de Instagram: su texto no se publica."""
    vistos, salida = set(), []
    for a in sorted(arts, key=lambda a: a["fecha"], reverse=True):
        if a["nicho"] == nicho and a.get("tema") == tema and a["fuente"] not in vistos and a.get("canal") != "instagram":
            vistos.add(a["fuente"])
            salida.append({"titulo": a["titulo"], "enlace": a["enlace"], "fuente": a["fuente"], "fecha": a["fecha"]})
            if len(salida) == k:
                break
    return salida


def _comparable(comp: dict | None) -> dict | None:
    """Pesos de cada tema (total y por nicho) en las dos semanas del panel, con peso fijo por fuente."""
    if not comp:
        return None
    pesos = comp["pesos"]
    salida = {}
    for clave, xs in (("actual", comp["arts"]), ("previa", comp["previos"])):
        xs = [a for a in xs if not a.get("tema_duda")]
        fac = _factor_fuente(xs, pesos)
        suma = sum(fac.values()) or 1e-9
        total_tema = Counter()
        for a in xs:
            total_tema[a.get("tema", OTROS)] += fac[id(a)]
        cuenta, total = _pesos(xs, pesos=pesos)
        salida[clave] = ({t: 100 * v / suma for t, v in total_tema.items()},
                         {n: {t: 100 * cuenta[n][t] / total[n] for t in cuenta[n]} for n in total if total[n]})
    return salida


def calcular(arts: list[dict], previos: list[dict], minimos: dict | None = None, comp: dict | None = None) -> dict:
    """Resumen de agenda de la semana para el dashboard.

    La semana anterior se informa solo con `comp` (el panel de comparacion.panel, si pasó el control): el «previo»
    de cada tema es el peso de hoy menos el cambio medido en el panel, así la diferencia que se muestra es la
    comparable. Sin `comp`, los campos de la semana anterior quedan vacíos."""
    from . import actores
    # Lo que la IA marcó con duda no cuenta en los pesos: mejor menos datos que datos mal asignados.
    dudosas = sum(1 for a in arts if a.get("tema_duda"))
    arts = [a for a in arts if not a.get("tema_duda")]
    previos = [a for a in previos if not a.get("tema_duda")]
    cuenta, total = _pesos(arts)
    fac = _factor_fuente(arts)
    cmp_ = _comparable(comp)
    bruto = Counter((a["nicho"], a.get("tema", OTROS)) for a in arts)
    minimos = minimos or {}
    actores_tema = actores.por_tema(arts)
    filas = []
    for t in temas() + [{"id": OTROS, "nombre": "Otros temas"}]:
        tid = t["id"]
        peso = {n: round(100 * cuenta[n][tid] / total[n], 1) for n in total if total[n]}
        peso_p = {}
        if cmp_:
            (tot_a, nic_a), (tot_p, nic_p) = cmp_["actual"], cmp_["previa"]
            peso_p = {n: round(peso[n] - (nic_a[n].get(tid, 0) - nic_p[n].get(tid, 0)), 1)
                      for n in peso if n in nic_a and n in nic_p}
        fuentes_por_nicho = defaultdict(set)
        for a in arts:
            if a.get("tema") == tid:
                fuentes_por_nicho[a["nicho"]].add(a["fuente"])
        alcanzados = sorted(n for n, fs in fuentes_por_nicho.items() if len(fs) >= minimos.get(n, 2))
        inclinacion = _inclinacion(cuenta, total, tid)
        motivo_incl = _inclinacion_no_valida(arts, tid, bruto)
        if motivo_incl:
            inclinacion = None
        total_tema = sum(1 for a in arts if a.get("tema") == tid)
        total_tema_p = sum(1 for a in previos if a.get("tema") == tid)
        peso_total = round(100 * sum(fac[id(a)] for a in arts if a.get("tema") == tid) / max(1e-9, sum(fac.values())), 1)
        cambio = round(cmp_["actual"][0].get(tid, 0) - cmp_["previa"][0].get(tid, 0), 1) if cmp_ else None
        filas.append({
            "id": tid, "nombre": t["nombre"], "publicaciones": total_tema, "publicaciones_previas": total_tema_p,
            "peso_total": peso_total,
            "peso_total_previo": round(peso_total - cambio, 1) if cambio is not None else None,
            "cambio_comparable": cambio,
            "peso": peso, "peso_previo": peso_p, "nichos": alcanzados, "n_nichos": len(alcanzados),
            "inclinacion": inclinacion, "inclinacion_motivo": motivo_incl,
            "ejemplos": {"derecha": _ejemplos(arts, "derecha", tid), "izquierda": _ejemplos(arts, "izquierda", tid),
                         "ambientalismo": _ejemplos(arts, "ambientalismo", tid, 2)},
            "actores": actores_tema.get(tid, {}),
        })
    fragiles = _fragiles(arts, {f["id"]: f["inclinacion"] for f in filas})
    for f in filas:
        f["inclinacion_fragil"] = f["id"] in fragiles
    filas.sort(key=lambda f: (f["id"] == OTROS, -f["peso_total"]))
    clasificados_ia = sum(1 for a in arts if a.get("tema_por") == "ia")
    return {"temas": filas, "por_ia": round(100 * clasificados_ia / max(1, len(arts))), "peso_fuente": ajustes().get("peso_fuente", "raiz"),
            "dudosas": dudosas, "version_prompt": VERSION_TEMAS,
            "version_vieja": sum(1 for a in arts if a.get("tema_por") == "ia" and _vieja(a.get("tema"), a.get("tema_version", 1))),
            "publicaciones": len(arts), "otros_pct": next((f["peso_total"] for f in filas if f["id"] == OTROS), 0)}


def tema_secundario(arts: list[dict], principal: str, minimo: float = 0.25) -> str:
    """Un segundo tema para la narrativa, si al menos `minimo` de sus publicaciones lo tienen (sin contar «otros»):
    el Subsidio Eléctrico es economía y, de forma subsidiaria, energía (Cata, 29-dic-2026). Vacío si no hay."""
    c = Counter(a.get("tema", OTROS) for a in arts if a.get("tema", OTROS) not in (principal, OTROS))
    if not c or not arts:
        return ""
    tema, n = c.most_common(1)[0]
    return tema if n / len(arts) >= minimo else ""


def tema_de(arts: list[dict]) -> str:
    """Tema más frecuente entre las publicaciones de una narrativa (sin contar 'otros' si hay alternativa)."""
    c = Counter(a.get("tema", OTROS) for a in arts)
    for tema, _ in c.most_common():
        if tema != OTROS:
            return tema
    return OTROS


LADOS = ("derecha", "izquierda", "ambientalismo")


def series(hasta: dt.date, semanas: int = 13, minimo: int = 150) -> dict:
    """Peso semanal de cada tema (total y en derecha, izquierda y ambientalismo) en las últimas `semanas`.

    Las semanas con menos de `minimo` publicaciones quedan vacías (None): sin histórico suficiente
    el porcentaje no es confiable. Usa la IA solo si la publicación ya fue clasificada antes (caché).
    """
    fechas, por_tema = [], defaultdict(lambda: {k: [] for k in ("total",) + LADOS})
    ids = [t["id"] for t in temas()] + [OTROS]
    for k in range(semanas - 1, -1, -1):
        fin = hasta - dt.timedelta(days=7 * k)
        arts = articulos_recientes(7, fin)
        clasificar(arts, con_ia=False)
        arts = [a for a in arts if not a.get("tema_duda")]
        fechas.append(fin.isoformat())
        cuenta, total = _pesos(arts)
        n_total = len(arts)
        fac = _factor_fuente(arts)
        por_tema_total, suma = Counter(), sum(fac.values()) or 1e-9
        for a in arts:
            por_tema_total[a.get("tema", OTROS)] += fac[id(a)]
        for tid in ids:
            s = por_tema[tid]
            s["total"].append(round(100 * por_tema_total[tid] / suma, 1) if n_total >= minimo else None)
            for lado in LADOS:
                ok = total[lado] >= max(20, minimo // 10)
                s[lado].append(round(100 * cuenta[lado][tid] / total[lado], 1) if ok else None)
    return {"semanas": fechas, "temas": dict(por_tema)}
