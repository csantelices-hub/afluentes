"""Pone nombre, término de búsqueda y marco a cada narrativa.

Si hay clave de la API de Claude (secreto ANTHROPIC_API_KEY), le pasa una
muestra de titulares y le pide un nombre corto, el término que la gente
buscaría en Google y el marco principal. Si no hay clave o falla, usa las
palabras de cada marco definidas en config/marcos.yaml.
"""
from __future__ import annotations

import json
import os
from collections import Counter

from .comun import DATOS, registrar_uso, ajustes, contiene, escribir_json, leer_json, log, marcos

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


def _con_claude(cliente, modelo: str, n: dict) -> dict:
    ids = {m["id"]: m["definicion"] for m in marcos()}
    muestra = "\n".join(f"- {a['titulo']}" for a in n["articulos"][:20])
    prompt = (
        "Estos titulares de medios chilenos de la última semana forman un mismo tema.\n"
        f"{muestra}\n\n"
        "Responde solo con un objeto JSON con estas claves:\n"
        '"nombre": nombre neutro del tema, en español, de 3 a 6 palabras, sin nombres de personas privadas;\n'
        '"busqueda": las 1 a 3 palabras que una persona en Chile escribiría en Google para buscarlo;\n'
        f'"marco": el marco principal con que se cuenta, uno de {list(ids)} ({json.dumps(ids, ensure_ascii=False)});\n'
        '"resumen": una frase neutra de qué trata.'
    )
    r = cliente.messages.create(model=modelo, max_tokens=300, messages=[{"role": "user", "content": prompt}])
    registrar_uso("narrativas", r)
    texto = r.content[0].text
    datos = json.loads(texto[texto.find("{"): texto.rfind("}") + 1])
    if datos.get("marco") not in ids:
        datos["marco"] = por_palabras([a["titulo"] for a in n["articulos"]])
    datos["por"] = "ia"
    return {k: datos.get(k, "") for k in ("nombre", "busqueda", "marco", "resumen", "por")}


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
              "por ejemplo [[0, 4], [2, 7, 9]]. No incluyas grupos que quedan solos.\n\n" + lista)
    try:
        r = cliente.messages.create(model=ajustes()["modelo_ia"], max_tokens=400,
                                    messages=[{"role": "user", "content": prompt}])
        registrar_uso("fusion", r)
        texto = r.content[0].text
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
        salida.append(base)
    salida += [n for i, n in enumerate(cand) if i not in usados] + narrativas[maximo:]
    salida.sort(key=lambda n: len({a["fuente"] for a in n["articulos"]}), reverse=True)
    return salida


def clasificar(narrativas: list[dict]) -> dict:
    """Agrega nombre, busqueda, marco y resumen a cada narrativa. Devuelve un resumen del uso."""
    cache = leer_json(CACHE, {})
    cliente = _cliente()
    modelo = ajustes()["modelo_ia"]
    uso = {"ia": 0, "palabras": 0, "cache": 0}
    for n in narrativas:
        if n["id"] in cache:
            n.update(cache[n["id"]])
            uso["cache"] += 1
            continue
        res = None
        if cliente:
            try:
                res = _con_claude(cliente, modelo, n)
            except Exception as exc:
                log.warning("Claude no clasificó %s: %s", n["id"], exc)
        res = res or _respaldo(n)
        uso[res["por"]] += 1
        n.update(res)
        if res["por"] == "ia":
            cache[n["id"]] = res
    escribir_json(CACHE, dict(list(cache.items())[-500:]))
    return uso
