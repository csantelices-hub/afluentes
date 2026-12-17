"""Lectura de la semana, con formato de minuta política.

Estructura (igual con IA o con plantilla):
- puntos: 3 a 5 titulares de la semana, una frase cada uno;
- temas: los 5 temas de agenda que más pesaron, con su cambio, inclinación y actor principal;
- analisis: secciones fijas, en este orden:
    1. Los temas de la semana
    2. Quién los empuja (actores)
    3. Cómo lo cuenta cada lado
    4. El ángulo ambiental
    5. Qué mirar la próxima semana
    6. Con cautela

Con clave de la API de Claude la redacta la IA los lunes, a partir de los números y de
titulares de ejemplo de cada lado; la versión de plantilla se rehace cada día para que no
contradiga los números del día. Siempre neutra: describe lo que muestran los datos, no opina.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import os

from .comun import DATOS, ajustes, preguntar_claude, escribir_json, leer_json, log, marcos, nichos

SECCIONES = ["Los temas de la semana", "Quién los empuja", "Cómo lo cuenta cada lado", "El ángulo ambiental",
             "Qué mirar la próxima semana", "Con cautela"]
TEMAS_AMBIENTALES = ("medio_ambiente", "energia_mineria")
# Temas que no se usan para comparar derecha e izquierda (cuentan en la agenda, pero no dicen mucho políticamente)
NO_POLITICOS = ("deporte_espectaculos", "animales", "tecnologia")


def _nombre_nicho(nid: str) -> str:
    return nichos().get(nid, {}).get("nombre", nid)


def _nombre_marco(mid: str) -> str:
    return next((m["nombre"] for m in marcos() if m["id"] == mid), mid or "sin marco")


def _pct(v) -> str:
    return "—" if v is None else f"{v:.1f} %".replace(".", ",")


_SIN_LADO = False  # True cuando la inclinación está «en revisión» (config/ajustes.yaml): no se menciona


def _lado(incl) -> str:
    if _SIN_LADO:
        return ""
    if incl is None:
        return "poco presente en ambos lados"
    if incl >= 0.4:
        return "pesa más en la derecha"
    if incl <= -0.4:
        return "pesa más en la izquierda"
    return "parejo entre derecha e izquierda"


def _temas(datos: dict) -> list[dict]:
    return [t for t in ((datos.get("agenda") or {}).get("temas") or []) if t["id"] != "otros"]


def _delta(t: dict) -> float | None:
    return None if t.get("peso_total_previo") is None else round(t["peso_total"] - t["peso_total_previo"], 1)


def _principal(t: dict, lado: str = "total") -> str | None:
    xs = (t.get("actores") or {}).get(lado) or []
    return xs[0]["nombre"] if xs else None


def resumen_temas(datos: dict, k: int = 5) -> list[dict]:
    """Los temas que más pesaron, listos para mostrar en la tarjeta de la lectura."""
    return [{"id": t["id"], "tema": t["nombre"], "peso": t["peso_total"], "cambio": _delta(t),
             "inclinacion": t["inclinacion"], "lado": _lado(t["inclinacion"]), "actor": _principal(t)}
            for t in _temas(datos)[:k]]


# ---------------- plantilla (sin IA) ----------------

def plantilla(datos: dict) -> dict:
    temas, narr = _temas(datos), datos.get("narrativas") or []
    actores = datos.get("actores") or []
    puntos, secciones = [], {}

    # 1. Temas
    if temas:
        top = temas[:5]
        t0 = top[0]
        d0 = _delta(t0)
        puntos.append(f"{t0['nombre']} fue el tema con más peso: {_pct(t0['peso_total'])} de lo publicado"
                      + (f" ({'+' if d0 >= 0 else ''}{d0:.1f} puntos)".replace(".", ",") if d0 is not None else "") + ".")
        lineas = []
        for t in top:
            d = _delta(t)
            cambio = "" if d is None else (f", {'sube' if d > 0.3 else 'baja' if d < -0.3 else 'estable'}"
                                            + (f" {abs(d):.1f} pts".replace(".", ",") if abs(d) > 0.3 else ""))
            lado = _lado(t["inclinacion"])
            lineas.append(f"{t['nombre']} ({_pct(t['peso_total'])}{cambio}{'; ' + lado if lado else ''})")
        secciones[SECCIONES[0]] = "Los cinco temas con más peso: " + "; ".join(lineas) + "."

    # 2. Actores
    if actores:
        partes = [f"{a['nombre']} ({a['menciones']})" for a in actores[:5]]
        txt = "Los más nombrados en todos los nichos: " + ", ".join(partes) + "."
        suben = [a for a in actores if (a.get("cambio_pct") or 0) >= 50 and a["menciones"] >= 20][:3]
        if suben:
            txt += " Suben con fuerza respecto de la semana anterior: " + ", ".join(
                f"{a['nombre']} (+{a['cambio_pct']} %)" for a in suben) + "."
        por_tema = [f"en {t['nombre'].lower()}, {_principal(t)}" for t in temas[:3] if _principal(t)]
        if por_tema:
            txt += " Por tema: " + "; ".join(por_tema) + "."
        secciones[SECCIONES[1]] = txt
        a0 = actores[0]
        puntos.append(f"{a0['nombre']} fue el actor más nombrado ({a0['menciones']} publicaciones).")

    # 3. Cada lado
    comparados = []
    politicos = [t for t in temas if t["id"] not in NO_POLITICOS]
    for t in politicos[:6]:
        der, izq = t["peso"].get("derecha", 0), t["peso"].get("izquierda", 0)
        if der + izq < 2:
            continue
        txt = f"{t['nombre']}: {_pct(der)} de lo que publicó la derecha digital y {_pct(izq)} de la izquierda"
        ad, ai = _principal(t, "derecha"), _principal(t, "izquierda")
        if ad or ai:
            txt += " (más nombrado: " + "; ".join(x for x in (f"derecha, {ad}" if ad else "", f"izquierda, {ai}" if ai else "") if x) + ")"
        ed, ei = (t.get("ejemplos") or {}).get("derecha") or [], (t.get("ejemplos") or {}).get("izquierda") or []
        if ed and ei:
            txt += f". Ejemplos: «{ed[0]['titulo']}» ({ed[0]['fuente']}) / «{ei[0]['titulo']}» ({ei[0]['fuente']})"
        comparados.append(txt + ".")
        if len(comparados) == 3:
            break
    der_mas = [t["nombre"].lower() for t in politicos if (t["inclinacion"] or 0) >= 0.4][:3]
    izq_mas = [t["nombre"].lower() for t in politicos if (t["inclinacion"] or 0) <= -0.4][:3]
    if der_mas or izq_mas:
        frase = "En la agenda de cada lado, " + "; ".join(x for x in (
            f"la derecha digital dedica proporcionalmente más a {', '.join(der_mas)}" if der_mas else "",
            f"la izquierda digital, a {', '.join(izq_mas)}" if izq_mas else "") if x) + "."
        comparados.insert(0, frase)
        puntos.append(frase)
    if comparados:
        secciones[SECCIONES[2]] = " ".join(comparados)

    # 4. Ángulo ambiental
    amb = [t for t in temas if t["id"] in TEMAS_AMBIENTALES]
    if amb:
        partes = []
        for t in amb:
            fuera = sorted(((n, v) for n, v in t["peso"].items() if n != "ambientalismo"), key=lambda kv: -kv[1])[:3]
            p = (f"{t['nombre']} pesa {_pct(t['peso'].get('ambientalismo', 0))} en el ambientalismo y {_pct(t['peso_total'])} en el total"
                 + (f"; {_lado(t['inclinacion'])}" if _lado(t["inclinacion"]) else ""))
            if fuera:
                p += "; fuera del ambientalismo, donde más pesa es " + ", ".join(f"{_nombre_nicho(n)} ({_pct(v)})" for n, v in fuera)
            if _principal(t):
                p += f"; actor más nombrado: {_principal(t)}"
            partes.append(p + ".")
        b = datos.get("brechas") or {}
        if b.get("afuera"):
            partes.append("Narrativas grandes afuera que el ambientalismo no tocó: " + "; ".join(b["afuera"][:3]) + ".")
        secciones[SECCIONES[3]] = " ".join(partes)

    # 5. Qué mirar
    mirar = []
    suben_t = sorted([t for t in temas if (_delta(t) or 0) >= 0.8], key=lambda t: -(_delta(t) or 0))[:3]
    if suben_t:
        mirar.append("Temas que suben: " + ", ".join(f"{t['nombre'].lower()} (+{_delta(t):.1f} pts)".replace(".", ",") for t in suben_t) + ".")
    nuevas = [r["nombre"] for r in narr if r.get("nueva") and r["n_nichos"] >= 2][:2]
    if nuevas:
        mirar.append("Narrativas nuevas que ya cruzan nichos: " + "; ".join(nuevas) + ".")
    tras = [r["nombre"] for r in narr if r["cuadrante"] == "trascendio"]
    if tras:
        mirar.append("Trascendieron (cruzan nichos y suben en Google): " + "; ".join(tras[:3]) + ".")
    if mirar:
        secciones[SECCIONES[4]] = " ".join(mirar)

    # 6. Cautela
    cautela = [a["texto"] for a in datos.get("avisos") or []]
    secciones[SECCIONES[5]] = " ".join(cautela) if cautela else "Sin avisos de datos incompletos esta semana."

    return {"puntos": puntos[:5], "temas": resumen_temas(datos),
            "analisis": [{"titulo": s, "texto": secciones[s]} for s in SECCIONES if s in secciones], "por": "plantilla"}


def _sin_medidas_en_revision(datos: dict) -> dict:
    """Copia de los datos sin las medidas «en revisión», para que la minuta no las use."""
    import copy
    global _SIN_LADO
    rev = set(ajustes().get("en_revision") or [])
    _SIN_LADO = "inclinacion" in rev
    d = copy.deepcopy(datos)
    for t in (d.get("agenda") or {}).get("temas") or []:
        if t.get("inclinacion_fragil"):  # depende de un solo medio: no se usa
            t["inclinacion"] = None
    if "inclinacion" in rev:
        for t in (d.get("agenda") or {}).get("temas") or []:
            t["inclinacion"] = None
    if "trascendio" in rev:
        for r in d.get("narrativas") or []:
            r["cuadrante"] = None
            r["busquedas"] = None
    return d


# ---------------- con IA ----------------

def _datos_para_ia(datos: dict) -> dict:
    temas = _temas(datos)[:8]
    return {
        "temas_de_agenda": [{
            "tema": t["nombre"], "peso_total_pct": t["peso_total"], "cambio_pts": _delta(t),
            "pct_en_derecha": t["peso"].get("derecha", 0), "pct_en_izquierda": t["peso"].get("izquierda", 0),
            "pct_en_ambientalismo": t["peso"].get("ambientalismo", 0), "inclinacion": t["inclinacion"],
            "actores": {lado: [a["nombre"] for a in (t.get("actores") or {}).get(lado, [])[:4]]
                        for lado in ("total", "derecha", "izquierda", "ambientalismo")},
            "titulares_derecha": [e["titulo"] for e in (t.get("ejemplos") or {}).get("derecha", [])],
            "titulares_izquierda": [e["titulo"] for e in (t.get("ejemplos") or {}).get("izquierda", [])],
            "titulares_ambientalismo": [e["titulo"] for e in (t.get("ejemplos") or {}).get("ambientalismo", [])],
        } for t in temas],
        "actores_semana": [{k: a.get(k) for k in ("nombre", "menciones", "cambio_pct", "lados")} for a in (datos.get("actores") or [])[:12]],
        # busquedas = veces que el pico de búsquedas de la semana supera lo habitual (None: pocas búsquedas)
        "narrativas": [{k: r.get(k) for k in ("nombre", "resumen", "nichos", "busquedas", "marco", "cuadrante", "tendencia", "nueva")}
                       for r in (datos.get("narrativas") or [])[:10]],
        "brechas": datos.get("brechas"), "avisos": [a["texto"] for a in datos.get("avisos") or []],
        "nombres_nichos": {k: v["nombre"] for k, v in nichos().items()},
        "nombres_marcos": {m["id"]: m["nombre"] for m in marcos()},
    }


_NUM = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(%|por ciento|pp|puntos)")


def _numeros_de(obj) -> set[float]:
    """Todos los números que aparecen en los datos que recibió la IA."""
    salida: set[float] = set()
    if isinstance(obj, dict):
        for v in obj.values():
            salida |= _numeros_de(v)
    elif isinstance(obj, list):
        for v in obj:
            salida |= _numeros_de(v)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        for x in (obj, 100 * obj):  # una inclinación 0.4 puede aparecer como 40 %; una caída de -82 como «82 %»
            salida |= {round(x, 1), round(x), round(abs(x), 1), round(abs(x))}
    elif isinstance(obj, str):
        for m in re.finditer(r"\d+(?:[.,]\d+)?", obj):
            salida.add(round(float(m.group().replace(",", ".")), 1))
    return salida


def cifras_sin_respaldo(lectura: dict, datos_ia: dict) -> list[str]:
    """Porcentajes y puntos de la minuta que no están en los datos (ni redondeados). Chequeo automático."""
    permitidos = _numeros_de(datos_ia)
    texto = " ".join(lectura.get("puntos", []) + [x["texto"] for x in lectura.get("analisis", [])])
    malas = []
    for m in _NUM.finditer(texto):
        v = float(m.group(1).replace(",", "."))
        if round(v, 1) not in permitidos and round(v) not in permitidos:
            malas.append(m.group(0))
    return malas


def con_claude(datos: dict) -> dict:
    """Minuta escrita por la IA, con un chequeo automático: si cita porcentajes que no están en los datos, se
    reescribe una vez avisándole cuáles; si vuelve a fallar, se usa la minuta de plantilla."""
    res = _con_claude(datos)
    malas = cifras_sin_respaldo(res, _datos_para_ia(datos))
    if malas:
        log.warning("La minuta citó cifras que no están en los datos: %s. Se reescribe.", ", ".join(malas))
        res = _con_claude(datos, corregir=malas)
        malas = cifras_sin_respaldo(res, _datos_para_ia(datos))
        if malas:
            log.warning("La minuta volvió a citar cifras sin respaldo (%s): se usa la plantilla.", ", ".join(malas))
            return plantilla(datos) | {"por": "plantilla", "motivo": "cifras sin respaldo en la versión de la IA"}
    return res


def _con_claude(datos: dict, corregir: list[str] | None = None) -> dict:
    rev = set(ajustes().get("en_revision") or [])
    extra = ""
    if corregir:
        extra += ("En una versión anterior citaste cifras que no están en los datos: " + ", ".join(corregir)
                  + ". Usa solo cifras que aparezcan tal cual en los datos y atribuye cada una al nicho, tema o "
                  "narrativa al que corresponde en los datos. ")
    if "inclinacion" in rev:
        extra += "No uses ni menciones la inclinación entre derecha e izquierda: esa medida está en revisión. "
    if "trascendio" in rev:
        extra += ("No digas que una narrativa «trascendió» ni uses las búsquedas en Google: esa medida está en revisión; "
                  "sí puedes decir en cuántos nichos aparece. ")
    prompt = (
        "Eres analista de Afluentes, observatorio interno de Sigue al Chungungo (FIMA) que mira qué temas y narrativas "
        "circulan en Chile y cómo los cubren distintos nichos, en especial la derecha digital, la izquierda digital y el "
        "ambientalismo. Con estos datos agregados de la semana escribe una minuta política en español de Chile.\n\n"
        "Reglas: describe lo que muestran los datos, sin opinar, recomendar ni tomar partido; no inventes cifras ni hechos "
        "que no estén en los datos; los porcentajes son la parte de lo publicado por cada nicho que trata de un tema "
        "(miden agenda, no posturas); la inclinación va de -1 (solo izquierda) a +1 (solo derecha); en las narrativas, "
        "«busquedas» es cuántas veces el día de más búsquedas en Google de la semana superó lo habitual (vacío: pocas búsquedas). Para describir cómo "
        "cuenta cada lado un tema, básate en los titulares de ejemplo y en los actores que nombra, y dilo con cautela "
        "(son muestras). Nombra solo personas públicas que aparezcan en los datos. Frases cortas y claras. " + extra + "\n\n"
        f"DATOS:\n{json.dumps(_datos_para_ia(datos), ensure_ascii=False)}\n\n"
        "Responde solo con un objeto JSON: {\"puntos\": [3 a 5 frases de una línea con lo principal], \"secciones\": "
        "{" + ", ".join(f'"{s}": "1 párrafo corto"' for s in SECCIONES) + "}}."
    )
    texto = preguntar_claude("lectura", prompt, 2000)
    res = json.loads(texto[texto.find("{"): texto.rfind("}") + 1])
    secs = res.get("secciones") or {}
    return {"puntos": [str(p) for p in res.get("puntos", [])][:5], "temas": resumen_temas(datos),
            "analisis": [{"titulo": s, "texto": str(secs[s])} for s in SECCIONES if secs.get(s)], "por": "ia"}


def escribir(datos: dict, forzar: bool = False) -> dict:
    datos = _sin_medidas_en_revision(datos)
    fecha = datos["fecha"]
    d = dt.date.fromisoformat(fecha)
    semana = f"{d.isocalendar().year}-S{d.isocalendar().week:02d}"
    ruta = DATOS / "lecturas" / f"{semana}.json"
    previa = leer_json(ruta)
    rev = sorted(ajustes().get("en_revision") or [])
    # Si cambian las medidas en revisión, la minuta de la semana se rehace (la vieja podría usarlas).
    if previa and not forzar and d.weekday() != 0 and previa.get("por") == "ia" and previa.get("en_revision", []) == rev:
        return previa
    lectura = None
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            lectura = con_claude(datos)
        except Exception as exc:
            log.warning("Claude no escribió la lectura: %s", exc)
    lectura = lectura or plantilla(datos)
    # Titulares de ejemplo: uno de la derecha y uno de la izquierda sobre el tema con más peso
    titulares = []
    for t in [x for x in _temas(datos) if x["id"] not in NO_POLITICOS][:2]:
        for lado in ("derecha", "izquierda"):
            ej = (t.get("ejemplos") or {}).get(lado) or []
            if ej and ej[0] not in titulares:
                titulares.append(ej[0] | {"lado": lado, "tema": t["nombre"]})
    if not titulares:
        titulares = [r["titulares"][0] for r in datos.get("narrativas", [])[:3] if r.get("titulares")]
    lectura |= {"semana": semana, "fecha": fecha, "titulares": titulares[:4], "en_revision": rev}
    escribir_json(ruta, lectura)
    return lectura
