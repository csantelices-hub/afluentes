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

from .comun import DATOS, ajustes, preguntar_claude, escribir_json, leer_json, log, marcos, nichos, normalizar

SECCIONES = ["Los temas de la semana", "Quién los empuja", "Cómo lo cuenta cada lado", "El ángulo ambiental",
             "Qué mirar la próxima semana", "Con cautela"]
TEMAS_AMBIENTALES = ("medio_ambiente", "energia_mineria")
# Temas que no se usan para comparar derecha e izquierda (cuentan en la agenda, pero no dicen mucho políticamente)
NO_POLITICOS = ("deporte_espectaculos", "estilo_vida", "animales", "tecnologia")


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
    # «Trascendió» se separó en dos (Cata, 28-dic-2026): se informa el cruce de nichos; las búsquedas, solo si no están
    # en revisión.
    cruzan = [r["nombre"] for r in narr if r["cuadrante"] in ("trascendio", "conversa")]
    if cruzan:
        mirar.append("Cruzaron a otras comunidades (5 nichos o más, de al menos 3 grupos y con voces propias): "
                     + "; ".join(cruzan[:3]) + ".")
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
    if "busquedas" in rev or "trascendio" in rev:
        # El cruce de nichos se puede usar; las búsquedas en Google no (dependen del término que eligió la IA).
        for r in d.get("narrativas") or []:
            r["cuadrante"] = ("cruza" if r.get("cuadrante") in ("trascendio", "conversa") else
                              "no_cruza" if r.get("cuadrante") else None)
            r["busquedas"] = None
    return d


# ---------------- con IA ----------------

def _mas_nichos(narrativas: list[dict]) -> dict:
    top = (narrativas or [])[:10]
    if not top:
        return {}
    maximo = max(r.get("n_nichos") or 0 for r in top)
    return {"n_nichos": maximo, "nombres": [r.get("nombre") for r in top if (r.get("n_nichos") or 0) == maximo]}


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
        "actores_semana": [{k: a.get(k) for k in ("nombre", "menciones", "cambio_pct", "nuevo", "lados")} for a in (datos.get("actores") or [])[:12]],
        # busquedas = día de más búsquedas de la semana en veces la referencia «horóscopo» (None: pocas búsquedas)
        "narrativas": [{k: r.get(k) for k in ("nombre", "resumen", "caso", "nichos", "n_nichos", "busquedas", "marco",
                                              "cuadrante", "tendencia", "nueva")}
                       for r in (datos.get("narrativas") or [])[:10]],
        # Ya calculado: la IA contaba mal los nichos (28-dic-2026: omitió el bono por hijo, también en 6 nichos).
        "narrativas_con_mas_nichos": _mas_nichos(datos.get("narrativas") or []),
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


_LADOS = ("derecha", "izquierda", "ambientalismo")
_NUM_LADO = re.compile(r"(\d+(?:[.,]\d+)?)\s*(%|por ciento|menciones|publicaciones)?\s*(?:de lo publicado\s*)?"
                       r"(?:en|de)\s+(?:la\s+|el\s+)?(derecha|izquierda|ambientalismo)")
_LADO_NUM = re.compile(r"(derecha|izquierda|ambientalismo)[^.;\d]{0,30}?(\d+(?:[.,]\d+)?)\s*(%|por ciento|menciones|publicaciones)")


def atribuciones_erradas(lectura: dict, datos_ia: dict) -> list[str]:
    """Cifras atribuidas a un lado (derecha, izquierda, ambientalismo) que no corresponden al tema o actor que nombra
    la misma frase. Atrapa el error más común de la minuta: la cifra existe, pero es de otro tema, actor o nicho."""
    temas = datos_ia.get("temas_de_agenda") or []
    actores = datos_ia.get("actores_semana") or []
    texto = " ".join(lectura.get("puntos", []) + [x["texto"] for x in lectura.get("analisis", [])])
    malas = []
    for frase in re.split(r"(?<=[.;])\s+", texto):
        f = normalizar(frase)
        en_frase = [t for t in temas if normalizar(t["tema"]) in f] + [a for a in actores if normalizar(a["nombre"]) in f]
        if not en_frase:
            continue
        directos = list(_NUM_LADO.finditer(f))
        usados = {m.start(1) for m in directos}  # «4 % en la izquierda» ya está: no se lee como «derecha … 4 %»
        pares = [(m.group(1), m.group(2), m.group(3)) for m in directos]
        pares += [(m.group(2), m.group(3), m.group(1)) for m in _LADO_NUM.finditer(f) if m.start(2) not in usados]
        for num, unidad, lado in pares:
            v = float(num.replace(",", "."))
            validos = set()
            for e in en_frase:
                for x in (e.get(f"pct_en_{lado}"), (e.get("lados") or {}).get(lado)):
                    if isinstance(x, (int, float)):
                        validos |= {round(x, 1), round(x)}
            if validos and round(v, 1) not in validos and round(v) not in validos:
                malas.append(f"{num}{' ' + unidad if unidad else ''} en {lado} (frase: «{frase.strip()[:90]}»)")
    return malas


# Lectura al revés de los porcentajes: «Medio ambiente tiene 58,5 % de su publicación en el nicho ambientalista».
# El dato es lo contrario: el 58,5 % de lo que publica el ambientalismo trata de medio ambiente.
_INVERTIDA = re.compile(
    r"\d+(?:[.,]\d+)?\s*%\s*(?:de\s+)?(?:su|sus)\s+(?:publicaci[oó]n|publicaciones|cobertura|peso|menciones)\s+"
    r"(?:est[aá]n?\s+|se\s+concentra\s+|viene\s+|proviene\s+)?(?:en|de|desde)\s+(?:el\s+|la\s+)?(?:nicho\s+)?"
    r"(?:ambientalis\w*|derecha|izquierda)"
    r"|\d+(?:[.,]\d+)?\s*%\s*de\s+(?:lo\s+(?:que\s+se\s+publica|publicado)\s+sobre|la\s+cobertura\s+de)\s+[^.;]{3,60}?\s+"
    r"(?:est[aá]|se\s+concentra|viene|proviene)\s+(?:en|de)\s+(?:el\s+|la\s+)?(?:nicho\s+)?(?:ambientalis\w*|derecha|izquierda)")


def porcentajes_invertidos(lectura: dict) -> list[str]:
    texto = " ".join(lectura.get("puntos", []) + [x["texto"] for x in lectura.get("analisis", [])])
    return [f"porcentaje leído al revés: «{m.group(0)}» (el dato es la parte de lo que publica ese nicho que trata del "
            f"tema, no la parte del tema que está en el nicho)" for m in _INVERTIDA.finditer(texto)]


_NUMEROS = {"un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
            "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15, "dieciseis": 16}
# «8 de 16 nichos»: el primer número es el de la narrativa; el segundo, el total (no se lee como «16 nichos»).
_N_NICHOS = re.compile(r"(?<!\bde )\b(\d+|" + "|".join(_NUMEROS) + r")\s+(?:de\s+(?:los\s+)?\d+\s+)?nichos?\b")
_VACIAS_N = {"de", "del", "la", "las", "el", "los", "en", "con", "por", "para", "y", "a", "al", "un", "una", "sobre", "tras"}


def _raices_n(texto: str) -> set[str]:
    return {w[:5] for w in normalizar(texto).split() if w not in _VACIAS_N and len(w) > 2}


def nichos_mal_contados(lectura: dict, datos_ia: dict) -> list[str]:
    """Lo que la minuta dice de los nichos de cada narrativa, contra los datos: «X (seis nichos)» debe ser el número
    real, y «las que llegan a más nichos» debe nombrar todas las que tienen el máximo. Atrapa errores que no son
    porcentajes (el 28-dic-2026 la minuta dejó fuera el bono por hijo, en 6 nichos como el derrame)."""
    narr = [r for r in datos_ia.get("narrativas") or [] if r.get("nombre")]
    if not narr:
        return []
    raices = [(r, _raices_n(r["nombre"])) for r in narr]

    def cual(fragmento):
        # Solo si una narrativa calza claramente mejor que las demás: con nombres parecidos («Crisis ambiental del río
        # Mapocho» y «Contaminación del río Mapocho…») no se adivina a cuál se refiere (falso aviso del 28-dic-2026).
        f = _raices_n(fragmento)
        orden = sorted(raices, key=lambda x: -len(x[1] & f))
        mejor = len(orden[0][1] & f)
        segundo = len(orden[1][1] & f) if len(orden) > 1 else 0
        return orden[0][0] if mejor >= 2 and mejor > segundo else None
    texto = " ".join(lectura.get("puntos", []) + [x["texto"] for x in lectura.get("analisis", [])])
    malas = []
    for frase in re.split(r"(?<=[.;])\s+", texto):
        f = normalizar(frase)
        # «el derrame en el Mapocho (seis nichos)»: el número va con la narrativa nombrada justo antes
        for parte in re.split(r",|\by\b|\)", f):
            m = _N_NICHOS.search(parte)
            r = cual(parte) if m else None
            if r and r.get("n_nichos") is not None:
                n = int(m.group(1)) if m.group(1).isdigit() else _NUMEROS[m.group(1)]
                if n != r["n_nichos"]:
                    malas.append(f"«{r['nombre']}» llega a {r['n_nichos']} nichos, no {n}")
        if "mas nichos" in f:
            maximo = (datos_ia.get("narrativas_con_mas_nichos") or {}).get("nombres") or []
            nombradas = {r["nombre"] for r, rz in raices if len(rz & _raices_n(frase)) >= 2}
            faltan = [x for x in maximo if x not in nombradas]
            if faltan:
                malas.append("dice cuáles llegan a más nichos pero omite " + ", ".join(f"«{x}»" for x in faltan))
    return malas


def problemas_minuta(lectura: dict, datos_ia: dict) -> list[str]:
    return (cifras_sin_respaldo(lectura, datos_ia) + atribuciones_erradas(lectura, datos_ia)
            + porcentajes_invertidos(lectura) + nichos_mal_contados(lectura, datos_ia))


def con_claude(datos: dict) -> dict:
    """Minuta escrita por la IA, con un chequeo automático: si cita porcentajes que no están en los datos, o
    atribuye a un lado una cifra que es de otro tema, actor o nicho, se reescribe una vez avisándole cuáles;
    si vuelve a fallar, se usa la minuta de plantilla."""
    res = _reintentar(lambda: _con_claude(datos))
    malas = problemas_minuta(res, _datos_para_ia(datos))
    if malas:
        log.warning("La minuta tiene cifras sin respaldo o mal atribuidas: %s. Se reescribe.", "; ".join(malas))
        res = _reintentar(lambda: _con_claude(datos, corregir=malas))
        malas = problemas_minuta(res, _datos_para_ia(datos))
        if malas:
            log.warning("La minuta volvió a fallar el chequeo (%s): se usa la plantilla.", "; ".join(malas))
            return plantilla(datos) | {"por": "plantilla", "motivo": "cifras sin respaldo o mal atribuidas en la versión de la IA"}
    return res


def _reintentar(fn, intentos: int = 2):
    """La IA a veces devuelve un JSON mal formado (una comilla sin escapar, una respuesta cortada): se pide de nuevo
    antes de caer en la plantilla (el 20-dic-2026 la minuta se perdió por un solo error de formato)."""
    for i in range(intentos):
        try:
            return fn()
        except (ValueError, KeyError, TypeError) as exc:
            if i == intentos - 1:
                raise
            log.warning("La minuta de la IA vino mal formada (%s): se pide de nuevo.", exc)


def _leer_json(texto: str) -> dict:
    """El objeto JSON de la respuesta, tolerando texto alrededor y comillas tipográficas usadas como delimitadores."""
    bruto = texto[texto.find("{"): texto.rfind("}") + 1]
    try:
        return json.loads(bruto)
    except ValueError:
        return json.loads(bruto.replace("“", '"').replace("”", '"'))


def _con_claude(datos: dict, corregir: list[str] | None = None) -> dict:
    rev = set(ajustes().get("en_revision") or [])
    extra = ""
    if corregir:
        extra += ("En una versión anterior citaste cifras que no están en los datos o que atribuiste al tema, actor o "
                  "nicho equivocado: " + "; ".join(corregir)
                  + ". Usa solo cifras que aparezcan tal cual en los datos y atribuye cada una al nicho, tema o "
                  "narrativa al que corresponde en los datos. ")
    if (datos.get("comparacion") or {}).get("confiable") is False:
        extra += ("No compares con la semana anterior ni digas que un tema, actor o narrativa sube, baja, crece o es "
                  "nueva: esta semana esa comparación no es confiable (cambió la recolección). Describe solo la semana actual. ")
    if "inclinacion" in rev:
        extra += "No uses ni menciones la inclinación entre derecha e izquierda: esa medida está en revisión. "
    if "busquedas" in rev or "trascendio" in rev:
        extra += ("No digas que una narrativa «trascendió» ni uses las búsquedas en Google: esa medida está en revisión. "
                  "Sí puedes decir en cuántos nichos aparece y si cruzó a otras comunidades (cuadrante «cruza»). ")
    prompt = (
        "Eres analista de Afluentes, observatorio interno de Sigue al Chungungo (FIMA) que mira qué temas y narrativas "
        "circulan en Chile y cómo los cubren distintos nichos, en especial la derecha digital, la izquierda digital y el "
        "ambientalismo. Con estos datos agregados de la semana escribe una minuta política en español de Chile.\n\n"
        "Reglas: describe lo que muestran los datos, sin opinar, recomendar ni tomar partido; no inventes cifras ni hechos "
        "que no estén en los datos; los porcentajes son la parte de lo publicado por cada nicho que trata de un tema "
        "(miden agenda, no posturas): pct_en_ambientalismo = 58,5 en «Medio ambiente» significa que el 58,5 % de lo que "
        "publicó el ambientalismo trata de medio ambiente, NO que el 58,5 % de lo publicado sobre medio ambiente esté en "
        "el ambientalismo (escríbelo como «el ambientalismo dedica 58,5 % de lo que publica a medio ambiente»); "
        "peso_total_pct es la parte de todo lo publicado que trata del tema; en actores_semana, «nuevo»: true significa "
        "que casi no se nombraba la semana anterior (no tiene porcentaje de cambio: dilo como que aparece esta semana); "
        "la inclinación va de -1 (solo izquierda) a +1 (solo derecha); en las narrativas, "
        "«busquedas» es cuánto se buscó en Google en su día de más búsquedas de la semana, en veces lo que se busca «horóscopo» un día normal (1 = lo mismo; vacío: pocas búsquedas). Para describir cómo "
        "cuenta cada lado un tema, básate en los titulares de ejemplo y en los actores que nombra, y dilo con cautela "
        "(son muestras). Nombra solo personas públicas que aparezcan en los datos. Frases cortas y claras. " + extra + "\n\n"
        f"DATOS:\n{json.dumps(_datos_para_ia(datos), ensure_ascii=False)}\n\n"
        "Responde solo con un objeto JSON válido: {\"puntos\": [3 a 5 frases de una línea con lo principal], \"secciones\": "
        "{" + ", ".join(f'"{s}": "1 párrafo corto"' for s in SECCIONES) + "}}. Dentro de los textos, para citar "
        "titulares o expresiones usa siempre comillas latinas «así», nunca comillas dobles."
    )
    texto = preguntar_claude("lectura", prompt, 3000)
    res = _leer_json(texto)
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
    # Se reescribe cada día: las cifras del tablero cambian a diario (ventana móvil de 7 días) y una minuta de otro
    # día citaría cifras que ya no calzan con las de la página. En el mismo día se reutiliza.
    if (previa and not forzar and previa.get("fecha") == fecha and previa.get("por") == "ia"
            and previa.get("en_revision", []) == rev):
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
