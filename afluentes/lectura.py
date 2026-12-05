"""Escribe la lectura de la semana: puntos breves y un análisis desplegable.

Se genera los lunes (o si la semana todavía no tiene lectura). Con clave de
la API de Claude la redacta la IA a partir de los números; si no, se arma con
una plantilla. Siempre neutra: describe, no opina.
"""
from __future__ import annotations

import json
import os

from .comun import DATOS, ajustes, escribir_json, leer_json, log, marcos, nichos

CUAD = {"trascendio": "Trascendió", "conversa": "Se conversa, pero no se busca",
        "busca": "Se busca, pero no cruza", "burbuja": "Se quedó en la burbuja"}


def _nombre_nicho(nid: str) -> str:
    return nichos().get(nid, {}).get("nombre", nid)


def _nombre_marco(mid: str) -> str:
    return next((m["nombre"] for m in marcos() if m["id"] == mid), mid or "sin marco")


def plantilla(datos: dict) -> dict:
    narr, temas = datos["narrativas"], datos["temas_fijos"]
    puntos, analisis = [], []
    if narr:
        top = max(narr, key=lambda r: (r["n_nichos"], r["busquedas"] or 0))
        nn = ", ".join(_nombre_nicho(n) for n in top["nichos"][:3])
        puntos.append(f'"{top["nombre"]}" fue la narrativa que más cruzó: apareció en {top["n_nichos"]} nichos'
                      f'{", sobre todo " + nn if nn else ""}, con marco de {_nombre_marco(top["marco"]).lower()}.')
        tras = [r["nombre"] for r in narr if r["cuadrante"] == "trascendio"]
        puntos.append("Trascendieron: " + "; ".join(tras) + "." if tras else
                      "Ninguna narrativa llegó esta semana al cuadrante \"Trascendió\".")
        busc = [r for r in narr if r["busquedas"] is not None]
        if busc:
            b = max(busc, key=lambda r: r["busquedas"])
            puntos.append(f'Lo que más subió en Google fue "{b["nombre"]}" (índice {b["busquedas"]}).')
        if top["recorrido"]:
            pasos = " → ".join(_nombre_nicho(p["nicho"]) for p in top["recorrido"])
            analisis.append({"titulo": "Recorrido", "texto": f'{top["nombre"]}: {pasos}.'})
        if top["regiones"]:
            regs = sorted(top["regiones"].items(), key=lambda kv: -kv[1])[:2]
            analisis.append({"titulo": "Regiones", "texto": f'Las búsquedas de "{top["nombre"]}" pesaron más en '
                             + " y ".join(r for r, _ in regs) + "."})
    subes = [t for t in temas if t["indice"] is not None and t["anterior"] is not None and t["indice"] - t["anterior"] >= 5]
    bajas = [t for t in temas if t["indice"] is not None and t["anterior"] is not None and t["anterior"] - t["indice"] >= 5]
    if subes or bajas:
        txt = "Entre los temas fijos"
        if subes:
            txt += ", subió " + ", ".join(t["nombre"].lower() for t in subes)
        if bajas:
            txt += (";" if subes else ",") + " bajó " + ", ".join(t["nombre"].lower() for t in bajas)
        puntos.append(txt + ".")
    nuevas = [r["nombre"] for r in narr if r["nueva"] and r["n_nichos"] >= 2]
    if nuevas:
        puntos.append("Tema nuevo para mirar: " + "; ".join(nuevas[:2]) + ".")
    if datos.get("avisos"):
        analisis.append({"titulo": "Con cautela", "texto": " ".join(a["texto"] for a in datos["avisos"])})
    return {"puntos": puntos[:5], "analisis": analisis, "por": "plantilla"}


def con_claude(datos: dict) -> dict:
    import anthropic
    resumen = {
        "narrativas": [{k: r[k] for k in ("nombre", "resumen", "nichos", "busquedas", "busquedas_previas", "intensidad",
                                         "interacciones", "canales", "marco", "confianza", "cuadrante", "tendencia", "recorrido", "regiones")}
                       for r in datos["narrativas"]],
        "temas_fijos": [{k: t[k] for k in ("nombre", "indice", "anterior", "nichos", "titulares")} for t in datos["temas_fijos"]],
        "brechas": datos["brechas"], "avisos": datos.get("avisos", []),
        "cuenta_propia_top": [{k: p[k] for k in ("texto", "interacciones", "tema", "narrativa")}
                              for p in ((datos.get("cuenta_propia") or {}).get("posts") or [])[:3]],
        "nombres_nichos": {k: v["nombre"] for k, v in nichos().items()},
        "nombres_marcos": {m["id"]: m["nombre"] for m in marcos()},
    }
    prompt = (
        "Eres analista de Afluentes, un observatorio interno de Sigue al Chungungo (FIMA) que mira qué narrativas "
        "salen de su nicho y llegan a más personas en Chile. Con estos datos agregados de la semana, escribe la "
        "lectura semanal en español de Chile, clara y neutra: describe lo que muestran los datos, sin opinar ni "
        "recomendar, sin inventar cifras y sin nombrar personas privadas. Usa los nombres de nichos y marcos, no sus ids.\n\n"
        f"{json.dumps(resumen, ensure_ascii=False)}\n\n"
        "Responde solo con un objeto JSON: {\"puntos\": [3 a 5 frases breves], \"analisis\": [{\"titulo\": ..., "
        "\"texto\": ...}] con 3 o 4 párrafos cortos sobre recorrido entre nichos, cómo lo contaron derecha e izquierda "
        "si aparece, regiones, cómo le fue a nuestra cuenta de Instagram si hay datos, y datos a mirar con cautela}."
    )
    r = anthropic.Anthropic().messages.create(model=ajustes()["modelo_ia"], max_tokens=1500,
                                               messages=[{"role": "user", "content": prompt}])
    texto = r.content[0].text
    res = json.loads(texto[texto.find("{"): texto.rfind("}") + 1])
    return {"puntos": [str(p) for p in res["puntos"]][:5],
            "analisis": [{"titulo": str(a["titulo"]), "texto": str(a["texto"])} for a in res.get("analisis", [])],
            "por": "ia"}


def escribir(datos: dict, forzar: bool = False) -> dict:
    fecha = datos["fecha"]
    import datetime as dt
    d = dt.date.fromisoformat(fecha)
    semana = f"{d.isocalendar().year}-S{d.isocalendar().week:02d}"
    ruta = DATOS / "lecturas" / f"{semana}.json"
    previa = leer_json(ruta)
    if previa and not forzar and d.weekday() != 0:
        return previa
    lectura = None
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            lectura = con_claude(datos)
        except Exception as exc:
            log.warning("Claude no escribió la lectura: %s", exc)
    lectura = lectura or plantilla(datos)
    titulares = []
    for r in datos["narrativas"][:3]:
        if r["titulares"]:
            titulares.append(r["titulares"][0])
    lectura |= {"semana": semana, "fecha": fecha, "titulares": titulares}
    escribir_json(ruta, lectura)
    return lectura
