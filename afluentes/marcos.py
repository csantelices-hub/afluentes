"""Pone nombre, término de búsqueda y marco a cada narrativa, y la depura.

Si hay clave de la API de Claude (secreto ANTHROPIC_API_KEY), le pasa los
titulares numerados (hasta 40) y le pide:
- si forman una noticia o debate concreto (si no, la narrativa se descarta);
- cuáles no tienen que ver con esa noticia (se sacan del grupo);
- un nombre corto, el término que la gente buscaría en Google, el marco y un resumen.
Si el grupo tiene más de 40 publicaciones, las que no entraron en la muestra se
conservan solo si se parecen a las que la IA dejó.

Sin clave o si falla, usa las palabras de cada marco de config/marcos.yaml.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from collections import Counter

import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

from .comun import (DATOS, preguntar_claude, ajustes, contiene, correcciones, escribir_json, extraer_json, hoy, leer_json,
                    log, marcos, nichos, normalizar, representativo,
                    titulares_a_la_vista)

CACHE = DATOS / "estado" / "marcos_cache.json"


def por_palabras(titulos: list[str]) -> str:
    conteo = Counter()
    for t in titulos:
        for m in marcos():
            if contiene(t, m.get("palabras", [])):
                conteo[m["id"]] += 1
    return conteo.most_common(1)[0][0] if conteo else "humano"


def _respaldo(n: dict) -> dict:
    titulos = [a["titulo"] for a in n["articulos"]]
    palabras = n["palabras"]
    nombre = representativo(n, 200)  # se publica: nunca el texto de Instagram
    if len(nombre) > 70:
        nombre = nombre[:67].rsplit(" ", 1)[0] + "…"
    dobles = [p for p in palabras[:3] if " " in p]
    busqueda = dobles[0] if dobles else (palabras[0] if palabras else "")
    return {"nombre": nombre, "busqueda": busqueda, "marco": por_palabras(titulos),
            "resumen": "", "por": "palabras"}


MUESTRA = 40
RUIDO = {"deporte_farandula": "deporte o farándula sin debate público", "efemeride": "efeméride sin anuncio ni polémica",
         "saludo": "saludos o mensajes de una fiesta", "servicio": "notas de servicio sin un hecho (anuncio, votación o polémica)"}


def _muestra(n: dict) -> list[dict]:
    """Las publicaciones más representativas del grupo (las más parecidas a su centro), una por fuente primero."""
    arts = n["articulos"]
    vec = n.get("_vec")
    if vec is not None and len(arts) > MUESTRA:
        X = vec.transform([normalizar(a["titulo"]) for a in arts])
        sims = cosine_similarity(X, n["centro"].reshape(1, -1)).ravel()
        orden = [arts[i] for i in sims.argsort()[::-1]]
    else:
        orden = list(arts)
    vistos, primero, resto = set(), [], []
    for a in orden:
        (resto if a["fuente"] in vistos else primero).append(a)
        vistos.add(a["fuente"])
    return (primero + resto)[:MUESTRA]


def _etiquetas() -> tuple[dict, dict]:
    """Nombre de cada nicho y postura política declarada de cada fuente (config/nichos.yaml)."""
    nom, post = {}, {}
    for nid, nicho in nichos().items():
        nom[nid] = nicho.get("nombre", nid)
        for f in nicho.get("fuentes") or []:
            if f.get("postura"):
                post[f["nombre"]] = f["postura"]
    return nom, post


def _criterios_equipo() -> str:
    """Los criterios y ejemplos (queda / fuera) que el equipo corrigió, para el prompt de cada narrativa."""
    c = correcciones()
    ej = [e for e in c["ejemplos"] if str(e.get("decision", "")) in ("queda", "fuera")]
    nombres = [e for e in c["ejemplos"] if str(e.get("decision", "")).startswith("nombre:")]
    if not c["criterios"] and not ej and not nombres:
        return ""
    return ("\n\nCriterios del equipo de Afluentes:\n" + "\n".join(f"- {x}" for x in c["criterios"]) +
            ("\nCasos ya decididos por el equipo:\n" +
             "\n".join(f"- «{e['narrativa']}»: {e['decision']}" + (f" ({e['motivo']})" if e.get("motivo") else "") for e in ej)
             if ej else "") +
            ("\nNombres corregidos por el equipo (nombra igual los casos parecidos):\n" +
             "\n".join(f"- «{e['narrativa']}» → «{e['decision'][7:].strip()}»" + (f" ({e['motivo']})" if e.get("motivo") else "")
                       for e in nombres) if nombres else ""))


PIDE_NOMBRE = (
    '"nombre": nombre neutro de la noticia o debate, en español, de 3 a 7 palabras, sin nombres de personas privadas. '
    'Nombra lo que cuenta la mayoría de estos titulares, no el caso en general: si tratan de una decisión concreta '
    '(una imputación, una querella, una clausura, una renuncia, la creación de un equipo de la Fiscalía), el nombre '
    'dice esa decisión («Imputación del CEO de Anglo American», no «Derrame de la mina Los Bronces»; «Equipo de la '
    'Fiscalía contra delitos ambientales», no «Crisis ambiental del derrame»). Usa «Crisis…» o el nombre del caso '
    'solo si los titulares cuentan el caso en general;\n')
PIDE_BUSQUEDA = (
    '"busqueda": 1 o 2 palabras que una persona en Chile escribiría de verdad en Google para buscarlo, como un '
    'nombre propio o una palabra clave («Mapocho», «Poduje», «IFE»); nunca una frase descriptiva;\n')
PIDE_RESUMEN = (
    '"resumen": una frase neutra con el hecho. Si fuentes de distintas posturas o nichos lo cuentan de forma claramente '
    'distinta, agrega una segunda frase con el contraste más fuerte (por ejemplo: «Los medios de derecha lo presentan '
    'como…; las organizaciones ambientales, como…»), basada solo en los titulares. Si todos lo cuentan parecido, no la agregues;\n')
PIDE_RUIDO = (
    '"ruido": exactamente uno de "no", "deporte_farandula", "efemeride", "saludo" o "servicio". "deporte_farandula" '
    'solo si la noticia principal es deporte, espectáculos o farándula y no cruzó a un debate público (famosos, '
    'humoristas o programas de farándula que comentan un caso de debate público, como el Mapocho, sí cruzaron: es '
    '"no"); "efemeride" solo si es un aniversario, día internacional o fiesta (Navidad, el Viejito Pascuero) sin '
    'anuncio, polémica ni decisión; "saludo" si son saludos o mensajes por una fiesta; "servicio" si son solo notas '
    'de servicio (cómo postular, cuándo se paga, horarios, cierres, qué comprar) sin un anuncio, una votación o una '
    'polémica. Cualquier otro caso, incluidas las mezclas y los titulares ajenos (eso va en "coherente" y "fuera"), '
    'es "no". ')
REGLAS_NOMBRE = (
    "Reglas para nombre y resumen: usa solo hechos que aparezcan en al menos 2 de estos titulares; no agregues "
    "años, cifras, causas ni lugares que no estén en ellos; nombra la institución exacta (la Cámara o el Senado, no "
    "«el Congreso» si solo actuó una); no uses calificativos de gravedad («irregularidades», «alto riesgo», «escándalo») "
    "si los titulares no los usan.")


def _con_claude(cliente, modelo: str, n: dict) -> dict:
    ids = {m["id"]: m["definicion"] for m in marcos()}
    muestra = _muestra(n)
    nom, post = _etiquetas()

    def etiqueta(a):
        e = nom.get(a.get("nicho"), a.get("nicho") or "")
        return f"[{e}{', ' + post[a['fuente']] if a.get('fuente') in post else ''}] "
    lista = "\n".join(f"{i}. {etiqueta(a)}{a['titulo'][:160]}" for i, a in enumerate(muestra))
    prompt = (
        "Estos titulares de medios y cuentas chilenas de la última semana quedaron agrupados como un mismo tema. "
        "Entre corchetes, el nicho de la fuente y, si la tiene declarada, su postura política.\n"
        f"{lista}\n\n"
        "Responde solo con un objeto JSON con estas claves:\n"
        '"coherente": true si la mayoría trata de una misma noticia, hecho o debate concreto; false si es una mezcla '
        'de cosas distintas o solo comparten una palabra o una sección (por ejemplo, «noticias de mujeres» o «temporada de verano»);\n'
        '"fuera": lista con los números de los titulares que NO tratan de esa noticia o debate principal;\n'
        + PIDE_NOMBRE + PIDE_BUSQUEDA +
        f'"marco": el marco principal con que se cuenta, uno de {list(ids)} ({json.dumps(ids, ensure_ascii=False)});\n'
        + PIDE_RESUMEN + PIDE_RUIDO +
        'El ruido se decide aparte: si marcas un ruido, igual responde "coherente" y "fuera" según si los '
        'titulares tratan de lo mismo (no marques todos como ajenos por ser ruido).\n\n'
        + REGLAS_NOMBRE + _criterios_equipo()
    )
    texto = preguntar_claude("narrativas", prompt, 1100, cliente)
    datos = extraer_json(texto)
    if datos.get("marco") not in ids:
        datos["marco"] = por_palabras([a["titulo"] for a in n["articulos"]])
    fuera = {muestra[i]["enlace"] for i in datos.get("fuera") or [] if isinstance(i, int) and 0 <= i < len(muestra)}
    res = {k: datos.get(k, "") or "" for k in ("nombre", "busqueda", "marco", "resumen")}
    aparte = None
    if not res["nombre"].strip() and datos.get("coherente", True):
        # A veces la IA dice que el grupo es coherente, marca todos los titulares como ajenos y no lo nombra. Repetir la
        # misma pregunta suele fallar igual (el 1-ene-2027 se perdió el desempleo de 9,7 %, con 30 medios; en el ensayo,
        # 2 de 3 veces). Se le pide solo el nombre y, más abajo, que diga cuáles titulares tratan de eso. Si ella misma
        # dijo que es una mezcla, no se pregunta más: queda fuera (el 25-dic se reintentaban 7 mezclas evidentes).
        aparte = _solo_nombre(cliente, lista)
        if not aparte:
            raise ValueError("la IA no le puso nombre al grupo")
        # El ruido también se toma de esta respuesta: el de la otra no es confiable (en el ensayo, el balance de tránsito de
        # Navidad salía «servicio», «efeméride» o «no» según la vez).
        datos["ruido"] = aparte.pop("ruido")
        res.update(aparte)
    clave_ruido = str(datos.get("ruido") or "").strip().lower()
    # Solo valores fijos: el 22-dic la IA usó el campo para comentar titulares sueltos y descartó el IFE y Epstein.
    ruido = RUIDO.get(clave_ruido, "")
    dice_coherente = bool(datos.get("coherente", True))
    if ((aparte or (clave_ruido not in RUIDO and not dice_coherente)) and res["nombre"].strip() and muestra
            and (not fuera or len(fuera) >= 0.9 * len(muestra))):
        # Respuesta contradictoria (diagnósticos del 28-dic-2026): «mezcla» con un nombre y resumen concretos y ningún
        # titular marcado como ajeno (pasó «Múltiples temas sobre inteligencia artificial») o todos marcados (se
        # perdieron Muga, el bono y el reajuste). Se pregunta de nuevo, en positivo: cuáles sí tratan de esa noticia.
        # También si el nombre se pidió aparte: así no se publica un grupo solo porque la IA le encontró un nombre.
        dentro = _segunda_mirada(cliente, lista, res["nombre"], res["resumen"], len(muestra))
        if dentro is not None:
            fuera = {muestra[i]["enlace"] for i in range(len(muestra)) if i not in dentro}
            mayoria = (ajustes().get("ia_mayoria_coherente_tema") or {}).get(n.get("tema"), ajustes().get("ia_mayoria_coherente", 0.6))
            dice_coherente = len(dentro) / len(muestra) >= mayoria
        elif aparte:
            raise ValueError("la IA nombró el grupo aparte, pero no dijo qué titulares tratan de eso")
    if clave_ruido in RUIDO and not aparte and res["nombre"].strip() and len(fuera) >= 0.8 * max(len(muestra), 1):
        # Diagnóstico del 28-dic-2026: cuando la IA quiere descartar por ruido, además marca todo como ajeno y dice
        # «mezcla». Así el descarte quedaba como «mezcla 0 %» y no se aplicaban las reglas del equipo (efeméride con
        # 20+ fuentes, casos queda). Si nombró el grupo y le puso ruido, es un solo tema: decide el ruido.
        dice_coherente, fuera = True, set()
    coherente, fuera, motivo = decidir(dice_coherente, fuera, len(muestra), res["nombre"], n.get("tema"))
    fuentes = len({a["fuente"] for a in n["articulos"] if a.get("enlace") not in fuera})
    minimo = ajustes().get("efemeride_min_fuentes", 20)
    if clave_ruido == "efemeride" and fuentes >= minimo:
        # Cata (28-dic-2026): una efeméride de la que hablan 20 fuentes o más ocupa la conversación y queda (el
        # Viejito Pascuero en Valparaíso, 25 fuentes). Los saludos quedan fuera siempre.
        ruido, motivo = "", f"efeméride, pero con {fuentes} fuentes: queda"
    if coherente and ruido:
        coherente, motivo = False, f"criterio del equipo: {ruido}"
    if aparte:
        motivo += " (el nombre se pidió aparte)"
    # Los nombres que el equipo corrigió se usan tal cual si el nombre calza casi igual (antes no se usaban: la revisión
    # pedía «nombre: …» pero ningún paso lo leía, 28-dic-2026).
    for e in correcciones()["ejemplos"]:
        d = str(e.get("decision", ""))
        if d.startswith("nombre:") and d[7:].strip() and coincide(res["nombre"], e.get("narrativa", ""), estricto=True):
            res["nombre"] = d[7:].strip()
            break
    # Los casos que el equipo decidió (queda / fuera) mandan sobre el juicio de la IA si el nombre calza casi igual
    # (el 23-dic la IA descartó como efeméride la Virgen del Carmen, que Cata había dejado). Una mezcla sigue fuera.
    for e in correcciones()["ejemplos"]:
        d = str(e.get("decision", ""))
        if d in ("queda", "fuera") and coincide(res["nombre"], e.get("narrativa", ""), estricto=True):
            if d == "fuera" and coherente:
                coherente, motivo = False, f"decisión del equipo: fuera («{e['narrativa']}»)"
            elif d == "queda" and not coherente and motivo.startswith("criterio del equipo"):
                coherente, motivo = True, f"decisión del equipo: queda («{e['narrativa']}»)"
            break
    res.update({"por": "ia", "coherente": coherente, "_fuera": fuera, "_motivo": motivo,
                "_muestra": {a["enlace"] for a in muestra}})
    return res


def _solo_nombre(cliente, lista: str) -> dict | None:
    """Nombre, búsqueda, resumen y ruido de un grupo que la IA dio por coherente sin nombrarlo. None si dice que no hay una
    noticia común o no responde bien."""
    prompt = (f"Estos titulares de medios y cuentas chilenas de la última semana quedaron agrupados como un mismo tema:\n{lista}\n\n"
              "¿Qué noticia, hecho o debate concreto comparte la mayoría? Responde solo con un objeto JSON con estas claves:\n"
              + PIDE_NOMBRE + PIDE_BUSQUEDA + PIDE_RESUMEN + PIDE_RUIDO +
              "\nSi no hay una noticia que comparta la mayoría, deja las claves vacías.\n\n" + REGLAS_NOMBRE + _criterios_equipo())
    try:
        datos = extraer_json(preguntar_claude("narrativas", prompt, 500, cliente))
        res = {k: str(datos.get(k) or "").strip() for k in ("nombre", "busqueda", "resumen", "ruido")}
    except Exception as exc:
        log.warning("La IA no respondió al pedirle solo el nombre de un grupo: %s", exc)
        return None
    return res if res["nombre"] else None


def _segunda_mirada(cliente, lista: str, nombre: str, resumen: str, n: int) -> set[int] | None:
    """Cuáles de los titulares numerados tratan de la noticia que la IA nombró. None si no responde bien."""
    prompt = (f"Estos titulares quedaron agrupados como un mismo tema:\n{lista}\n\n¿Cuáles tratan de esta noticia o "
              f"debate concreto: «{nombre}» ({resumen})? Responde solo con un objeto JSON {{\"dentro\": [números]}} con los "
              "números de los titulares que SÍ tratan de ella (lista vacía si ninguno), sin texto antes ni después.")
    try:
        datos = extraer_json(preguntar_claude("narrativas", prompt, 400, cliente)) or {}
        return {int(i) for i in datos.get("dentro") or [] if str(i).strip().isdigit() and 0 <= int(i) < n}
    except Exception as exc:
        log.warning("Segunda mirada de la IA sobre «%s» falló: %s", nombre, exc)
        return None


_NOMBRE_DE_MEZCLA = re.compile(r"\b(mezcla|temas? (diversos|distintos|variados)|varios temas|sin (noticia|tema|hecho|narrativa) "
                               r"com[uú]n|titulares (diversos|dispersos|sobre temas)|m[uú]ltiples temas)\b", re.I)


def decidir(dice_coherente: bool, fuera: set, n_muestra: int, nombre: str, tema: str | None = None) -> tuple[bool, set, str]:
    """Si el grupo es una narrativa, según lo que la IA marcó titular por titular y no solo su sí/no global, que a
    veces contradice sus propias marcas (22-dic-2026: «coherente» con los 40 titulares marcados como ajenos; «mezcla»
    con 31 de 38 titulares sobre las 40 horas). Devuelve (coherente, ajenos que se sacan, motivo)."""
    dentro = 1 - len(fuera) / n_muestra if n_muestra else 0
    if not nombre.strip():
        # Llega acá cuando la IA dice que es una mezcla y no la nombra (si dice «coherente» sin nombre, se reintenta).
        return False, fuera, "mezcla sin noticia común (la IA no la nombró)"
    if _NOMBRE_DE_MEZCLA.search(nombre):
        # Diagnóstico del 28-dic-2026: «Mezcla de noticias económicas, mineras y ambientales» quedó como «coherente».
        return False, fuera, "mezcla (la IA la nombró como mezcla)"
    if dice_coherente and dentro < 0.2:
        return True, set(), "coherente, pero marcó casi todo como ajeno: se ignoran esas marcas"
    # Por tema (Cata, 28-dic-2026: en medio ambiente basta la mitad; se perdían alertas de calor y lluvias con 50-52 %).
    mayoria = (ajustes().get("ia_mayoria_coherente_tema") or {}).get(tema, ajustes().get("ia_mayoria_coherente", 0.6))
    if not dice_coherente and dentro >= mayoria:
        return True, fuera, f"la IA dijo mezcla, pero {round(100 * dentro)} % de la muestra es la misma noticia"
    if dice_coherente:
        return True, fuera, "coherente"
    return False, fuera, f"mezcla ({round(100 * dentro)} % de la muestra en la noticia principal)"


def depurar(n: dict, fuera: set[str], muestra: set[str], umbral: float = 0.2) -> None:
    """Saca las publicaciones que la IA marcó como ajenas. Las que no entraron en la muestra se
    quedan solo si se parecen a lo que quedó."""
    dentro = [a for a in n["articulos"] if a["enlace"] in muestra and a["enlace"] not in fuera]
    sin_revisar = [a for a in n["articulos"] if a["enlace"] not in muestra]
    vec = n.get("_vec")
    if sin_revisar and dentro and vec is not None:
        Xd = vec.transform([normalizar(a["titulo"]) for a in dentro])
        centro = np.asarray(Xd.mean(axis=0))
        sims = cosine_similarity(vec.transform([normalizar(a["titulo"]) for a in sin_revisar]), centro).ravel()
        dentro += [a for a, s in zip(sin_revisar, sims) if s >= umbral]
        n["centro"] = np.asarray(vec.transform([normalizar(a["titulo"]) for a in dentro]).mean(axis=0)).ravel()
    elif sin_revisar and not fuera:
        dentro += sin_revisar
    n["articulos"] = dentro
    n["articulos_previos"] = [a for a in n.get("articulos_previos", []) if a["enlace"] not in fuera]


def _cliente():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    try:
        import anthropic
        return anthropic.Anthropic()
    except Exception as exc:
        log.warning("No se pudo iniciar la API de Claude: %s", exc)
        return None


def _juntar(partes: list[dict]) -> dict:
    """Une grupos que son la misma narrativa: queda el nombre del más grande y todas las publicaciones, sin repetir.
    Un grupo sin nombre (los que se suman para completar una narrativa) nunca pone el nombre."""
    partes = sorted(partes, key=lambda n: (not n.get("nombre"), -len({a["fuente"] for a in n["articulos"]})))
    base = dict(partes[0])
    for clave in ("articulos", "articulos_previos"):
        vistos, lista = set(), []
        for p in partes:
            for a in p.get(clave, []):
                k = a.get("enlace") or (a["fuente"], a["titulo"])
                if k not in vistos:
                    vistos.add(k)
                    lista.append(a)
        base[clave] = lista
    if len({id(p.get("_vec")) for p in partes}) > 1:  # temas distintos: vocabulario propio
        from . import narrativas as _narr
        _narr.revectorizar(base)
    return base


_VACIAS = {"de", "del", "la", "las", "el", "los", "en", "con", "por", "para", "y", "a", "al", "un", "una", "sobre", "tras", "ante"}


def _palabras_nombre(n: dict) -> set[str]:
    return {w for w in normalizar(n.get("nombre") or "").split() if w not in _VACIAS and len(w) > 2}


def parecidas(narrativas: list[dict], umbral: float = 0.5) -> list[tuple[int, int]]:
    """Pares de narrativas cuyos nombres comparten la mitad o más de sus palabras (y al menos 3): candidatas a ser
    el mismo hecho. Se le señalan a la IA para que las mire con cuidado; ella decide si se unen."""
    pal = [_palabras_nombre(n) for n in narrativas]
    pares = []
    for i in range(len(narrativas)):
        for j in range(i + 1, len(narrativas)):
            comunes = pal[i] & pal[j]
            if len(comunes) >= 3 and len(comunes) / len(pal[i] | pal[j]) >= umbral:
                pares.append((i, j))
    return pares


def similitud_contenido(narrativas: list[dict]) -> np.ndarray:
    """Cuánto se parecen los titulares de cada par de narrativas (0 a 1), con un vocabulario común a todas.
    Medido el 22-dic-2026: los mismos casos partidos en dos temas daban 0,19 a 0,44 (Rau en «Gobierno» y en
    «Trabajo»; Los Bronces en «Medio ambiente» y en «Energía»), y noticias distintas 0,12 o menos."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from . import narrativas as _narr
    textos = [" ".join(normalizar(a["titulo"]) for a in (x.get("articulos") or [])[:300]) or normalizar(x.get("nombre") or "")
              for x in narrativas]
    try:
        X = TfidfVectorizer(stop_words=list(_narr.PARADAS), max_df=0.5, sublinear_tf=True).fit_transform(textos)
    except ValueError:  # vocabulario vacío (por ejemplo, en pruebas con pocos titulares)
        return np.zeros((len(narrativas), len(narrativas)))
    return cosine_similarity(X)


def _raices(texto: str) -> set[str]:
    """Palabras del nombre recortadas a 5 letras: «imputación» e «imputado» cuentan como la misma."""
    return {w[:5] for w in normalizar(texto or "").split() if w not in _VACIAS and len(w) > 2}


def coincide(nombre: str, referencia: str, estricto: bool = False) -> bool:
    """Si el nombre de una narrativa corresponde a uno anotado por el equipo: la IA cambia un poco el nombre de un día
    a otro («Renuncia de Muga a directorio de ENAP» / «Renuncia de Cristián Muga en ENAP»). `estricto` (para unir a la
    fuerza): casi las mismas palabras en los dos nombres; si no, «Clausura de Los Bronces por derrame en el río
    Mapocho» calzaría con «Derrame minero en el río Mapocho»."""
    a, b = _raices(nombre), _raices(referencia)
    comunes = a & b
    if not (a and b) or len(comunes) < 2:
        return False
    return len(comunes) / (len(a | b) if estricto else min(len(a), len(b))) >= 0.6


def pares_del_equipo(narrativas: list[dict], clave: str, estricto: bool = False) -> list[tuple[int, int, dict]]:
    """Pares de la lista que el equipo anotó en correcciones_ia.yaml (`no_unir` o `unir`)."""
    salida = []
    for p in correcciones()[clave]:
        for i, x in enumerate(narrativas):
            for j in range(i + 1, len(narrativas)):
                y = narrativas[j]
                nx, ny = x.get("nombre") or "", y.get("nombre") or ""
                if ((coincide(nx, p["a"], estricto) and coincide(ny, p["b"], estricto))
                        or (coincide(nx, p["b"], estricto) and coincide(ny, p["a"], estricto))):
                    salida.append((i, j, p))
    return salida


# Relaciones entre dos narrativas que van juntas (criterio de Cata, 28-dic-2026); "decision" y "distinto" no se unen.
# En la revisión de 10 narrativas del 28-dic Cata pidió narrativas más completas: con las reacciones y declaraciones,
# los seguimientos, los análisis del mismo ámbito, la prevención que provoca el hecho y las leyes económicas similares.
JUNTAS = {"mismo_hecho", "efecto", "relato", "reaccion", "seguimiento", "analisis", "prevencion", "ley_similar"}


def _criterios_union() -> str:
    """Reglas del equipo para unir narrativas (correcciones_ia.yaml: criterios_union), para el prompt de uniones."""
    reglas = correcciones().get("criterios_union") or []
    return "\n\nReglas del equipo:\n" + "\n".join(f"- {x}" for x in reglas) if reglas else ""


def temas_del_equipo(nombre: str) -> tuple[str | None, str | None]:
    """(tema principal, tema secundario) que el equipo fijó para una narrativa: «tema:economia» o
    «tema:economia+energia_mineria» (Cata, 29-dic-2026: el Subsidio Eléctrico va en economía y, de forma subsidiaria,
    en energía). (None, None) si ningún ejemplo calza con el nombre."""
    for e in correcciones()["ejemplos"]:
        d = str(e.get("decision", ""))
        if d.startswith("tema:") and nombre and coincide(nombre, str(e.get("narrativa", "")), estricto=True):
            partes = [x.strip() for x in d[5:].split("+")]
            return partes[0], (partes[1] if len(partes) > 1 else None)
    return None, None


def tema_del_equipo(nombre: str) -> str | None:
    """Tema que el equipo fijó para una narrativa (ejemplos con decision tema:<id>), si el nombre calza casi igual.
    El tema de una narrativa sale de la mayoría de sus titulares; esto lo corrige cuando el equipo decidió otro (Cata,
    28-dic-2026: la renuncia de Muga va en probidad porque renunció por conflicto de interés, aunque sus titulares
    hablen de ENAP)."""
    return temas_del_equipo(nombre)[0]


def _casos_union() -> str:
    """Los pares que el equipo ya decidió, para el prompt de la IA que une narrativas."""
    c = correcciones()
    lineas = [f"- «{p['a']}» y «{p['b']}»: {'van juntas' if k == 'unir' else 'van separadas'}"
              + (f" ({p['motivo']})" if p.get("motivo") else "") for k in ("unir", "no_unir") for p in c[k]]
    return "\n\nCasos ya decididos por el equipo (aplica el mismo criterio a pares parecidos):\n" + "\n".join(lineas) if lineas else ""


def unir_repetidas(narrativas: list[dict], registro: list | None = None, distintas: int = 0,
                   solo_sumar: bool = False) -> list[dict]:
    """Después de nombrarlas: une narrativas que son el mismo hecho y quedaron separadas.

    Criterio de Cata (28-dic-2026): se unen solo si son el mismo hecho o sus efectos directos (el derrame del Mapocho
    con la muerte de aves y la crisis hídrica). Las decisiones de autoridades sobre un caso (clausura, imputación,
    renuncias) son narrativas aparte, que después se agrupan bajo el caso (asignar_casos). En este orden:
    1. los pares que el equipo decidió en correcciones_ia.yaml: `no_unir` nunca se unen (ni por encadenamiento) y
       `unir` se unen si los nombres calzan casi igual (si calzan a medias, el par va a la IA);
    2. las que tienen exactamente el mismo nombre;
    3. las que tienen titulares casi idénticos (similitud ≥ union_contenido.unir, 0,5): con 0,35 se unió sola la
       imputación del CEO de Anglo con el Mapocho (0,37, diagnóstico del 28-dic);
    4. las dudosas los decide la IA, par por par, con el criterio y los casos del equipo: similitud entre
       union_contenido.dudar y unir, nombres muy parecidos o el mismo término de búsqueda. Antes el mismo término
       («Mapocho») las unía solo, y juntaba hechos distintos según la palabra que la IA eligiera ese día.
    Con similitud menor que dudar no se unen nunca, salvo por el equipo. Todo se anota en `registro` (para la revisión
    semanal). Las primeras `distintas` ya se revisaron entre sí (al llenar): no se juntan unas con otras, ni siquiera
    a través de una nueva parecida a dos de ellas (el 25-dic una candidata de relleno pegó la querella contra Anglo con
    el Mapocho).

    Con `solo_sumar` (para completar las narrativas que ya quedaron con grupos chicos que no revisó la IA), las nuevas
    solo se suman a una de las primeras `distintas`: no se comparan entre sí y las que no se suman a ninguna se botan.
    Cuando la unión es de leyes económicas similares, la IA le pone un nombre que diga qué cambia en cada una."""
    registro = registro if registro is not None else []
    n = len(narrativas)
    if n < 2:
        return narrativas
    S = similitud_contenido(narrativas)

    def nombre(k):  # un grupo sin nombre (al completar) se anota con su primer titular
        x = narrativas[k]
        return x.get("nombre") or ("(grupo) " + titulares_a_la_vista(x["articulos"], 1, 100)[0] if x.get("articulos") else "")

    def anotar(i, j, por):
        registro.append({"a": nombre(i), "b": nombre(j),
                         "similitud": round(float(S[i, j]), 2), "por": por})
    padre = list(range(n))

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    def con_fija(r):
        return any(raiz(k) == r for k in range(distintas))

    # Pares que no pueden quedar juntos, ni directo ni por encadenamiento (A=B y B=C uniría A con C).
    separados = []
    for i, j, _ in pares_del_equipo(narrativas, "no_unir"):
        separados.append((i, j))
        anotar(i, j, "el equipo las separó")

    def choca(ri, rj):
        return any({raiz(a), raiz(b)} == {ri, rj} for a, b in separados)

    def unir(i, j):
        ri, rj = raiz(i), raiz(j)
        if ri == rj or (con_fija(ri) and con_fija(rj)) or choca(ri, rj):
            return False
        padre[ri] = rj
        return True

    # Los que el equipo unió se unen solos si el nombre calza casi igual; si calza a medias, los decide la IA (que ve
    # los casos del equipo en el prompt).
    leyes = set()  # uniones de leyes distintas: llevan un nombre nuevo que diga qué cambia en cada una
    for i, j, p in pares_del_equipo(narrativas, "unir", estricto=True):
        if unir(i, j):
            anotar(i, j, "el equipo las unió")
            if p.get("renombrar"):
                leyes.update((i, j))
    unir_a_medias = {(i, j) for i, j, _ in pares_del_equipo(narrativas, "unir")}
    visto = {}
    for i, x in enumerate(narrativas):
        k = normalizar(x.get("nombre") or "").strip()
        if k in visto and unir(i, visto[k]):
            anotar(visto[k], i, "mismo nombre")
        elif k:
            visto.setdefault(k, i)
    por_busqueda = {}
    for i, x in enumerate(narrativas):
        k = normalizar(x.get("busqueda") or "").strip()
        if k:
            por_busqueda.setdefault(k, []).append(i)
    misma_busqueda = {(a, b) for idx in por_busqueda.values() for a in idx for b in idx if a < b}
    u = ajustes().get("union_contenido") or {}
    umbral_unir, umbral_dudar = u.get("unir", 0.5), u.get("dudar", 0.15)
    por_nombre = set(parecidas(narrativas))
    dudosos = []
    for i in range(n):
        for j in range(i + 1, n):
            if raiz(i) == raiz(j):
                continue
            if (i < distintas and j < distintas) or (solo_sumar and i >= distintas):
                continue
            if S[i, j] >= umbral_unir:
                if unir(i, j):
                    log.info("Narrativas unidas por contenido (%.2f): «%s» + «%s»", S[i, j], narrativas[i].get("nombre"),
                             narrativas[j].get("nombre"))
                    anotar(i, j, "contenido")
            elif (S[i, j] >= umbral_dudar or ((i, j) in por_nombre and S[i, j] >= umbral_dudar / 2)
                  or (i, j) in misma_busqueda or (i, j) in unir_a_medias):
                dudosos.append((i, j))
    # Las primeras `distintas` ya se compararon entre sí (no se pregunta de nuevo: antes se repetía cada par en el
    # registro); con solo_sumar, tampoco las nuevas entre sí.
    dudosos = [(i, j) for i, j in dudosos if raiz(i) != raiz(j) and not choca(raiz(i), raiz(j))
               and not (j < distintas) and not (solo_sumar and i >= distintas)]
    cliente = _cliente() if dudosos else None
    if cliente:
        def linea(i):
            x = narrativas[i]
            tits = " / ".join(a["titulo"][:110] for a in _muestra(x)[:4]) if x.get("articulos") else ""
            fuentes = f" ({len({a['fuente'] for a in x['articulos']})} fuentes)" if x.get("articulos") else ""
            if not x.get("nombre"):  # grupo chico sin revisar (al completar): solo sus titulares
                return f"(grupo sin nombre){fuentes} [titulares: {tits}]"
            return f"«{x.get('nombre', '')}»{fuentes} — {x.get('resumen', '')}" + (f" [titulares: {tits}]" if tits else "")
        lista = "\n".join(f"{k}: A) {linea(i)}\n   B) {linea(j)}" for k, (i, j) in enumerate(dudosos))
        prompt = ("Cada número es un par de narrativas de la semana en medios y redes chilenas (A y B: nombre — resumen y "
                  "titulares). Una narrativa es un hecho con todo lo que lo rodea. Para cada par, di cuál es la relación "
                  "entre A y B, con una de estas palabras:\n"
                  "- \"mismo_hecho\": cuentan el mismo hecho, aunque lo nombren distinto o uno lo cuente en general y el "
                  "otro por un detalle («Contaminación del río Mapocho por Anglo American» y «Derrame minero de Los Bronces "
                  "en el Mapocho»; el tranque de relaves de Los Bronces y el derrame; dos partes de la misma renuncia, "
                  "votación o cambio de gabinete; las notas de servicio de un hecho, como cuándo se paga o cómo postular, "
                  "con ese hecho; las medidas de distintas autoridades que detienen la misma faena, como la paralización "
                  "de la SMA o del Tribunal Ambiental y la clausura de Sernageomin);\n"
                  "- \"seguimiento\": uno es una actualización del otro (nuevos datos, cifras, balances o noticias de los "
                  "días siguientes sobre el mismo hecho: los «updates» de un ataque o de una emergencia);\n"
                  "- \"efecto\": uno es un efecto directo del otro sobre las personas, la economía o el territorio (la "
                  "muerte de aves y peces, la crisis hídrica, las verduras contaminadas o los agricultores afectados por un "
                  "derrame; el riesgo de rebalse por deshielos en la misma faena);\n"
                  "- \"reaccion\": uno son reacciones o declaraciones sobre el hecho del otro: políticos, parlamentarios, "
                  "gremios, alcaldes u otros gobiernos que opinan, critican o piden algo, sin que eso sea una decisión;\n"
                  "- \"analisis\": uno analiza o profundiza el mismo ámbito del otro (en una encuesta de aprobación, las "
                  "notas sobre la caída o el alza y sus causas; en una ley, los análisis de sus efectos);\n"
                  "- \"prevencion\": uno son recomendaciones de prevención o de salud que el otro provoca (con una ola de "
                  "calor, cómo protegerse o reconocer un golpe de calor), aunque vengan de otro tema;\n"
                  "- \"relato\": uno es un relato general de la crisis o del caso (balances, cronologías, «crisis "
                  "ambiental por…»), que cuenta el hecho principal del otro, aunque mencione de pasada decisiones de "
                  "autoridades;\n"
                  "- \"ley_similar\": son dos leyes o reformas económicas similares que se discuten o despachan la misma "
                  "semana (el reajuste del sector público, la reforma al mercado de capitales MK4 y el bono por hijo);\n"
                  "- \"decision\": uno trata principalmente de una decisión o acción concreta de una autoridad, un "
                  "tribunal, el Congreso o una institución sobre el caso (una clausura, una imputación, una querella, una "
                  "renuncia, un pedido de renuncia, una medida cautelar), distinta del otro: es su propia narrativa aunque "
                  "hable del mismo caso, empresa o lugar («Querella contra Anglo American», «Imputación del CEO de Anglo "
                  "American» y «Renuncia de Cristián Muga en ENAP» son decision entre sí y respecto del derrame). Si uno de "
                  "los dos trata principalmente de esa decisión, responde decision aunque el otro sea un relato general; "
                  "un relato general que solo menciona decisiones entre otras cosas no es decision;\n"
                  "- \"distinto\": hechos distintos (dos nombramientos, dos decisiones distintas del mismo ministro, "
                  "leyes de ámbitos distintos, o temas que solo comparten área o protagonista)."
                  + _criterios_union() + _casos_union() + "\n\nPares:\n" + lista +
                  "\n\nResponde solo con un objeto JSON {\"número del par\": \"relación\"} con todos los pares (por ejemplo "
                  "{\"0\": \"decision\", \"1\": \"mismo_hecho\"}), sin texto antes ni después.")
        # Antes la IA respondía solo la lista de pares a unir, y su juicio cambiaba de una corrida a otra (diagnósticos
        # del 28-dic: la querella unida al derrame en una corrida, separada en otra). Ahora clasifica la relación y el
        # código une según el criterio de Cata: mismo hecho, efecto directo o relato general, sí; decisión o distinto, no.
        # Con el prompt largo, a veces la IA explicaba en vez de responder y se perdían todas las uniones: se reintenta
        # una vez y, si igual falla, no se toma como que la IA separó todo.
        si, relacion = None, {}
        for intento in range(2):
            try:
                texto = preguntar_claude("fusion", prompt, max(600, 200 + 12 * len(dudosos)), cliente)
                abre = min((p for p in (texto.find("{"), texto.find("[")) if p >= 0), default=-1)
                if abre >= 0 and texto[abre] == "[":  # formato antiguo: lista de pares que van juntos
                    si = {k for k in extraer_json(texto, "[") or [] if isinstance(k, int) and 0 <= k < len(dudosos)}
                else:
                    for k, v in (extraer_json(texto) or {}).items():
                        if str(k).strip().isdigit() and 0 <= int(k) < len(dudosos):
                            relacion[int(k)] = str(v).strip().lower()
                    si = {k for k, v in relacion.items() if v in JUNTAS}
                break
            except Exception as exc:
                log.warning("Claude no pudo revisar narrativas dudosas (intento %s): %s", intento + 1, exc)
    if cliente and si is not None:
        for k in range(len(dudosos)):
            if k not in si:
                separados.append(dudosos[k])
                anotar(*dudosos[k], "la IA las separó")
                if k in relacion:
                    registro[-1]["relacion"] = relacion[k]
        # Se aplican primero los pares más parecidos.
        for k in sorted(si, key=lambda k: -S[dudosos[k]]):
            i, j = dudosos[k]
            if raiz(i) == raiz(j):
                continue
            if choca(raiz(i), raiz(j)):
                log.info("No se unen «%s» y «%s»: juntarlas uniría narrativas separadas",
                         narrativas[i].get("nombre"), narrativas[j].get("nombre"))
                continue
            if unir(i, j):
                log.info("Narrativas unidas por la IA (%.2f): «%s» + «%s»", S[i, j], narrativas[i].get("nombre"),
                         narrativas[j].get("nombre"))
                anotar(i, j, "ia")
                if k in relacion:
                    registro[-1]["relacion"] = relacion[k]
                    if relacion[k] == "ley_similar":
                        leyes.update((i, j))
    else:
        # Sin IA (falta la clave o no respondió): se mantiene lo de antes, el mismo término de búsqueda las une. Queda
        # anotado («sin IA») y main lo muestra como aviso en el tablero.
        if dudosos and cliente:
            registro.append({"a": "", "b": "", "similitud": 0, "por": f"la IA no respondió sobre {len(dudosos)} pares (sin IA)"})
        for i, j in dudosos:
            if (i, j) in misma_busqueda and unir(i, j):
                anotar(i, j, "misma búsqueda (sin IA)")
    grupos = {}
    for i in range(n):
        grupos.setdefault(raiz(i), []).append(i)
    if solo_sumar:  # las nuevas que no se sumaron a ninguna de las primeras no quedan
        grupos = {r: g for r, g in grupos.items() if min(g) < distintas}
    salida = []
    for g in grupos.values():
        if len(g) == 1:
            salida.append(narrativas[g[0]])
            continue
        junta = _juntar([narrativas[i] for i in g])
        if leyes & set(g):
            _nombrar_union(junta, [narrativas[i] for i in g if narrativas[i].get("nombre")], cliente or _cliente(),
                           registro)
        salida.append(junta)
    unidas = n - len(salida)
    if unidas:
        log.info("Narrativas repetidas unidas: %s", unidas)
    return salida


def _nombrar_union(junta: dict, partes: list[dict], cliente, registro: list) -> None:
    """Pone un nombre y un resumen a una narrativa que junta hechos distintos que van juntos (Cata, 28-dic-2026: el
    reajuste, la MK4 y el bono por hijo; la paralización y la clausura de Los Bronces). Con el nombre de la más grande, el reajuste quedaba escondido bajo «Bono…».
    Si la IA no responde, queda el nombre de la más grande y se anota en el registro (no pasa en silencio)."""
    lista = "\n".join(f"- «{p.get('nombre', '')}»: {p.get('resumen', '')}" for p in partes)
    prompt = ("Estas narrativas de la semana en Chile se unieron en una sola porque son hechos que van juntos (leyes "
              "o reformas similares, o medidas de distintas autoridades sobre lo mismo):\n" + lista + "\n\nEscribe un "
              "nombre de 14 palabras o menos que diga qué cambia concretamente en cada una (por ejemplo «Reajuste de "
              "sueldos públicos, bono por hijo y reforma MK4 despachados» o «Paralización y clausura de Los Bronces»), y un "
              "resumen de una o dos oraciones fiel a los resúmenes, sin agregar datos. Responde solo con JSON "
              "{\"nombre\": \"…\", \"resumen\": \"…\"}.")
    try:
        res = extraer_json(preguntar_claude("fusion", prompt, 300, cliente)) or {}
        nombre, resumen = str(res.get("nombre") or "").strip(), str(res.get("resumen") or "").strip()
        if not nombre:
            raise ValueError("la respuesta no trae nombre")
        registro.append({"a": " + ".join(p.get("nombre", "") for p in partes), "b": nombre, "similitud": 0,
                         "por": "nombre de la unión de leyes"})
        junta["nombre"] = nombre
        if resumen:
            junta["resumen"] = resumen
    except Exception as exc:
        log.warning("No se pudo nombrar la unión de leyes (%s): queda «%s»", exc, junta.get("nombre"))
        registro.append({"a": " + ".join(p.get("nombre", "") for p in partes), "b": junta.get("nombre", ""),
                         "similitud": 0, "por": "unión de leyes sin nombre nuevo (la IA no respondió)"})


def asignar_casos(narrativas: list[dict], cliente=None) -> dict:
    """Agrupa bajo un caso las narrativas que son hechos distintos de un mismo caso más amplio (decisión de Cata,
    28-dic-2026: el derrame, la clausura de Los Bronces, la imputación del CEO de Anglo y la renuncia de Muga son
    narrativas separadas, agrupadas bajo «la crisis del Mapocho»). Marca n["caso"] (vacío si no comparte caso con
    otra) y devuelve {caso: [nombres]}. Reusa los nombres de casos de los últimos 14 días para que no cambien."""
    for x in narrativas:
        x["caso"] = ""
    if len(narrativas) < 2 or cliente is None:
        return {}
    ruta = DATOS / "estado" / "casos.json"
    previos = leer_json(ruta, {})
    lista = "\n".join(f"{k}: «{x.get('nombre', '')}» — {x.get('resumen', '')[:220]}" for k, x in enumerate(narrativas))
    criterios_caso = correcciones().get("criterios_caso") or []
    prompt = ("Estas son las narrativas de la semana en medios y redes chilenas (número: nombre — resumen). Algunas "
              "pueden ser hechos distintos de un mismo caso más amplio: por ejemplo, el derrame de un río, la clausura de "
              "la mina responsable, la imputación de su gerente y la renuncia de un funcionario ligado a la empresa son "
              "parte de un mismo caso, y también lo son las de otros temas que vienen de él (las verduras contaminadas, "
              "las protestas, el impacto económico, los famosos que lo comentan). Solo es el mismo caso si un hecho viene "
              "del otro o todos vienen del mismo origen; "
              "no basta con compartir área, gobierno o protagonista (dos medidas económicas distintas no son un caso).\n"
              "Responde solo con un objeto JSON {\"número\": \"nombre del caso\"} con las narrativas que comparten caso "
              "con al menos otra de la lista; las demás no van. Nombre del caso: de 2 a 5 palabras, neutro, el mismo "
              "para todas las del caso (por ejemplo, «Crisis del Mapocho»)."
              + ("\nCriterios del equipo:\n" + "\n".join(f"- {x}" for x in criterios_caso) if criterios_caso else "")
              + ("\nCasos de los días anteriores: usa el mismo nombre si es el mismo caso: " +
                 ", ".join(f"«{c}»" for c in previos) if previos else "") + "\n\n" + lista +
              "\n\nResponde solo con el objeto JSON (o {} si ninguna comparte caso), sin texto antes ni después.")
    try:
        datos = extraer_json(preguntar_claude("casos", prompt, 500, cliente)) or {}
    except Exception as exc:
        log.warning("Claude no pudo agrupar las narrativas en casos: %s", exc)
        return {}
    casos = {}
    for k, v in datos.items():
        try:
            i = int(k)
        except (TypeError, ValueError):
            continue
        nombre = str(v or "").strip()
        if 0 <= i < len(narrativas) and nombre:
            casos.setdefault(nombre, []).append(i)
    casos = {c: idx for c, idx in casos.items() if len(idx) >= 2}  # un caso con una sola narrativa no agrupa nada
    for c, idx in casos.items():
        for i in idx:
            narrativas[i]["caso"] = c
    hoy_ = hoy().isoformat()
    limite = (hoy() - dt.timedelta(days=14)).isoformat()
    previos = {c: f for c, f in previos.items() if f >= limite} | {c: hoy_ for c in casos}
    escribir_json(ruta, previos)
    return {c: [narrativas[i].get("nombre") for i in idx] for c, idx in casos.items()}


def fusionar(narrativas: list[dict], maximo: int = 60, registro: list | None = None) -> list[dict]:
    """Antes de revisarlos con IA, junta los grupos que son claramente la misma noticia partida en dos temas
    (titulares muy parecidos: similitud ≥ union_contenido.previa). Antes lo hacía la IA mirando 3 titulares por
    grupo, y a veces juntaba cosas distintas: el 22-dic-2026 pegó un grupo de deporte con el IFE para cesantes y la
    mezcla se descartó. Las dudas finas se resuelven después, con los grupos ya limpios (unir_repetidas)."""
    cand = narrativas[:maximo]
    if len(cand) < 2:
        return narrativas
    umbral = (ajustes().get("union_contenido") or {}).get("previa", 0.25)
    S = similitud_contenido(cand)
    padre = list(range(len(cand)))

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i
    for i in range(len(cand)):
        for j in range(i + 1, len(cand)):
            if S[i, j] >= umbral and raiz(i) != raiz(j):
                padre[raiz(j)] = raiz(i)
                if registro is not None:  # para la revisión semanal: antes estas uniones no quedaban anotadas
                    registro.append({"a": representativo(cand[i]), "b": representativo(cand[j]), "similitud": round(float(S[i, j]), 2),
                                     "por": "antes de la IA"})
    grupos = {}
    for i in range(len(cand)):
        grupos.setdefault(raiz(i), []).append(cand[i])
    salida = [g[0] if len(g) == 1 else _juntar(g) for g in grupos.values()] + narrativas[maximo:]
    if len(salida) < len(narrativas):
        log.info("Grupos de la misma noticia juntados antes de la IA: %s", len(narrativas) - len(salida))
    salida.sort(key=lambda n: len({a["fuente"] for a in n["articulos"]}), reverse=True)
    return salida


def clasificar(narrativas: list[dict], min_fuentes: int = 3) -> dict:
    """Nombra, clasifica y depura cada narrativa. Marca n["descartar"] = True en las que la IA
    considera una mezcla sin noticia común o que quedan con menos de `min_fuentes` fuentes.
    Devuelve un resumen del uso."""
    cache = leer_json(CACHE, {})
    cliente = _cliente()
    modelo = ajustes()["modelo_ia"]
    uso = {"ia": 0, "palabras": 0, "cache": 0, "descartadas": 0, "depuradas": 0}
    for n in narrativas:
        res = None
        if cliente:
            for intento in range(2):
                try:
                    res = _con_claude(cliente, modelo, n)
                    break
                except Exception as exc:
                    log.warning("Claude no clasificó %s (intento %s): %s", n["id"], intento + 1, exc)
            if res is None:
                # Hay IA pero esta respuesta falló (cortada o mal formada): el grupo no se limpió, así que no se publica.
                n["descartar"] = n["fallo_ia"] = True
                uso["descartadas"] += 1
                uso["fallidas"] = uso.get("fallidas", 0) + 1
                # Antes solo quedaba en el log: ahora sale en la revisión semanal y como aviso en el tablero.
                uso.setdefault("detalle", []).append({"id": n["id"], "tema": n.get("tema"), "nombre": "",
                                                      "fuentes": [len({a["fuente"] for a in n["articulos"]})] * 2,
                                                      "queda": False, "motivo": "la IA falló dos veces: no se revisó",
                                                      "ejemplos": titulares_a_la_vista(n["articulos"])})
                continue
        if res is None and n["id"] in cache:  # sin IA hoy: se usa el nombre que tuvo antes
            n.update(cache[n["id"]])
            uso["cache"] += 1
            continue
        if res is None:
            res = _respaldo(n)
        else:
            antes = len(n["articulos"])
            f_antes = len({a["fuente"] for a in n["articulos"]})
            previos_grupo = list(n["articulos"])
            depurar(n, res.pop("_fuera"), res.pop("_muestra"))
            # Lo que la IA sacó del grupo vuelve a la búsqueda (narrativas.reagrupar): un grupo grande se tragaba
            # noticias más chicas que se perdían (el 24-dic, la mortandad de aves dentro del grupo del Mapocho).
            quedan = {id(a) for a in n["articulos"]} if res["coherente"] else set()
            uso.setdefault("sobrantes", []).extend(a for a in previos_grupo if id(a) not in quedan)
            if len(n["articulos"]) < antes:
                uso["depuradas"] += 1
            motivo = res.pop("_motivo", "")
            f_despues = len({a["fuente"] for a in n["articulos"]})
            if res["coherente"] and f_despues < min_fuentes:
                motivo = f"quedó con {f_despues} fuentes tras sacar lo ajeno"
            elif not res["coherente"] and f_antes >= 40:
                # Verificado el 28-dic-2026: el grupo gigante (78 fuentes, 519 publicaciones) era todo el caso Los
                # Bronces (querellas, disculpas del CEO, medidas cautelares, lechugas…): muchos hechos que comparten
                # «Anglo American» y «Mapocho». Sus titulares vuelven a agruparse por hecho si faltan narrativas.
                motivo = (f"grupo grande con varios hechos distintos ({f_antes} fuentes; por ejemplo, todo un caso): "
                          "sus titulares se vuelven a agrupar si faltan narrativas")
            queda = res.pop("coherente") and f_despues >= min_fuentes
            if not queda:
                n["descartar"] = True
                uso["descartadas"] += 1
            # Con titulares de ejemplo: la revisión de los lunes se los muestra a Cata para decidir sin abrir los datos.
            uso.setdefault("detalle", []).append({"id": n["id"], "tema": n.get("tema"), "nombre": res.get("nombre"),
                                                  "fuentes": [f_antes, f_despues], "queda": queda, "motivo": motivo,
                                                  "ejemplos": titulares_a_la_vista(n["articulos"] or previos_grupo)})
            log.info("Narrativa %s «%s» (%s → %s fuentes): %s — %s", n["id"], res.get("nombre") or "sin nombre",
                     f_antes, f_despues, "queda" if queda else "fuera", motivo)
        uso[res["por"]] += 1
        n.update(res)
        if res["por"] == "ia" and not n.get("descartar"):
            cache[n["id"]] = res
    escribir_json(CACHE, dict(list(cache.items())[-500:]))
    return uso
