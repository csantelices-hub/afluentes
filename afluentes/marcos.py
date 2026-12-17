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

import json
import os
from collections import Counter

import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

from .comun import DATOS, preguntar_claude, ajustes, contiene, escribir_json, leer_json, log, marcos, normalizar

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
    nombre = n.get("central") or titulos[0]
    if len(nombre) > 70:
        nombre = nombre[:67].rsplit(" ", 1)[0] + "…"
    dobles = [p for p in palabras[:3] if " " in p]
    busqueda = dobles[0] if dobles else (palabras[0] if palabras else "")
    return {"nombre": nombre, "busqueda": busqueda, "marco": por_palabras(titulos),
            "resumen": "", "por": "palabras"}


MUESTRA = 40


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


def _con_claude(cliente, modelo: str, n: dict) -> dict:
    ids = {m["id"]: m["definicion"] for m in marcos()}
    muestra = _muestra(n)
    lista = "\n".join(f"{i}. {a['titulo'][:160]}" for i, a in enumerate(muestra))
    prompt = (
        "Estos titulares de medios y cuentas chilenas de la última semana quedaron agrupados como un mismo tema.\n"
        f"{lista}\n\n"
        "Responde solo con un objeto JSON con estas claves:\n"
        '"coherente": true si la mayoría trata de una misma noticia, hecho o debate concreto; false si es una mezcla '
        'de cosas distintas o solo comparten una palabra o una sección (por ejemplo, «noticias de mujeres» o «temporada de verano»);\n'
        '"fuera": lista con los números de los titulares que NO tratan de esa noticia o debate principal;\n'
        '"nombre": nombre neutro de la noticia o debate, en español, de 3 a 7 palabras, sin nombres de personas privadas;\n'
        '"busqueda": 1 o 2 palabras que una persona en Chile escribiría de verdad en Google para buscarlo, como un '
        'nombre propio o una palabra clave («Mapocho», «Poduje», «IFE»); nunca una frase descriptiva;\n'
        f'"marco": el marco principal con que se cuenta, uno de {list(ids)} ({json.dumps(ids, ensure_ascii=False)});\n'
        '"resumen": una frase neutra de qué trata.\n\n'
        "Reglas para nombre y resumen: usa solo hechos que aparezcan en al menos 2 de estos titulares; no agregues "
        "años, cifras, causas ni lugares que no estén en ellos; nombra la institución exacta (la Cámara o el Senado, no "
        "«el Congreso» si solo actuó una); no uses calificativos de gravedad («irregularidades», «alto riesgo», «escándalo») "
        "si los titulares no los usan."
    )
    texto = preguntar_claude("narrativas", prompt, 900, cliente)
    datos = json.loads(texto[texto.find("{"): texto.rfind("}") + 1])
    if datos.get("marco") not in ids:
        datos["marco"] = por_palabras([a["titulo"] for a in n["articulos"]])
    fuera = {muestra[i]["enlace"] for i in datos.get("fuera") or [] if isinstance(i, int) and 0 <= i < len(muestra)}
    res = {k: datos.get(k, "") for k in ("nombre", "busqueda", "marco", "resumen")}
    res.update({"por": "ia", "coherente": bool(datos.get("coherente", True)), "_fuera": fuera,
                "_muestra": {a["enlace"] for a in muestra}})
    return res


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


def fusionar(narrativas: list[dict], maximo: int = 30) -> list[dict]:
    """Con IA, junta grupos que son el mismo tema. Sin clave, los deja como están."""
    cliente = _cliente()
    if not cliente or len(narrativas) < 2:
        return narrativas
    cand = narrativas[:maximo]
    lista = "\n".join(f"{i}: " + " / ".join(a["titulo"] for a in n["articulos"][:3]) for i, n in enumerate(cand))
    prompt = ("Cada línea es un grupo de titulares chilenos de esta semana (número: ejemplos). Algunos grupos son el "
              "mismo tema o noticia. Responde solo con JSON: una lista de listas con los números que deben unirse, "
              "por ejemplo [[0, 4], [2, 7, 9]]. Une solo grupos sobre la misma noticia o hecho concreto, no por "
              "compartir área (dos noticias distintas de fútbol no se unen). No incluyas grupos que quedan solos ni "
              "expliques nada.\n\n" + lista)
    try:
        texto = preguntar_claude("fusion", prompt, 1000, cliente)
        uniones = json.loads(texto[texto.find("["): texto.rfind("]") + 1])
    except Exception as exc:
        log.warning("Claude no pudo juntar grupos: %s", exc)
        return narrativas
    usados, salida = set(), []
    for u in uniones:
        idx = [i for i in u if isinstance(i, int) and 0 <= i < len(cand) and i not in usados]
        if len(idx) < 2:
            continue
        usados.update(idx)
        partes = sorted((cand[i] for i in idx), key=lambda n: -len(n["articulos"]))
        base = dict(partes[0])
        base["articulos"] = [a for p in partes for a in p["articulos"]]
        base["articulos_previos"] = [a for p in partes for a in p.get("articulos_previos", [])]
        if len({id(p.get("_vec")) for p in partes}) > 1:  # temas distintos: vocabulario propio
            from . import narrativas as _narr
            _narr.revectorizar(base)
        salida.append(base)
    salida += [n for i, n in enumerate(cand) if i not in usados] + narrativas[maximo:]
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
                n["descartar"] = True
                uso["descartadas"] += 1
                uso["fallidas"] = uso.get("fallidas", 0) + 1
                continue
        if res is None and n["id"] in cache:  # sin IA hoy: se usa el nombre que tuvo antes
            n.update(cache[n["id"]])
            uso["cache"] += 1
            continue
        if res is None:
            res = _respaldo(n)
        else:
            antes = len(n["articulos"])
            depurar(n, res.pop("_fuera"), res.pop("_muestra"))
            if len(n["articulos"]) < antes:
                uso["depuradas"] += 1
            if not res.pop("coherente") or len({a["fuente"] for a in n["articulos"]}) < min_fuentes:
                n["descartar"] = True
                uso["descartadas"] += 1
        uso[res["por"]] += 1
        n.update(res)
        if res["por"] == "ia" and not n.get("descartar"):
            cache[n["id"]] = res
    escribir_json(CACHE, dict(list(cache.items())[-500:]))
    return uso
