"""Comparación con la semana anterior sobre un panel estable de fuentes.

Por qué: la comparación usaba todo lo recolectado cada semana, y lo recolectado cambia por razones que no tienen
que ver con lo que se publicó. El 22-dic-2026 las mismas 379 cuentas de Instagram trajeron 7 mil publicaciones una
semana y 20 mil la siguiente (cambió la frecuencia de las tandas), y ese día entraron 34 fuentes y salieron 41. Las
alzas de actores y temas mezclaban eso con cambios reales.

Cómo:
- Panel: solo las fuentes que trajeron datos las dos semanas por el mismo canal (sitio, Instagram, YouTube…).
- Peso fijo por fuente: cada fuente pesa lo mismo las dos semanas (la raíz de su volumen promedio), así que una
  fuente que publica o se recolecta el triple no cambia los porcentajes por eso; solo cambia si habla de otra cosa.
- Control: si el panel cubre poco de lo publicado, o algún canal importante cambió mucho de volumen dentro del
  panel, o la comparación está «en revisión» (ajustes), no se compara y el tablero lo dice.
"""
from __future__ import annotations

import datetime as dt
import math
from collections import Counter

from .comun import ajustes, hoy


def _clave(a: dict) -> tuple[str, str]:
    return a["fuente"], a.get("canal") or "?"


def panel(arts: list[dict], previos: list[dict]) -> dict:
    """Las publicaciones de las dos semanas restringidas al panel, los pesos fijos por fuente y cómo quedó el panel."""
    ka, kp = Counter(map(_clave, arts)), Counter(map(_clave, previos))
    comunes = set(ka) & set(kp)
    arts_p = [a for a in arts if _clave(a) in comunes]
    prev_p = [a for a in previos if _clave(a) in comunes]
    na, np_ = Counter(a["fuente"] for a in arts_p), Counter(a["fuente"] for a in prev_p)
    pesos = {f: math.sqrt((na[f] + np_[f]) / 2) for f in na}
    # Volumen por canal dentro del panel: si un canal triplica, se está recolectando distinto, no publicando más.
    canales = {}
    total_panel = sum(ka[c] for c in comunes) or 1
    for canal in {c for _, c in comunes}:
        cs = [c for c in comunes if c[1] == canal]
        a, p = sum(ka[c] for c in cs), sum(kp[c] for c in cs)
        canales[canal] = {"actual": a, "previa": p, "razon": round(a / p, 2) if p else None,
                          "parte": round(a / total_panel, 2)}
    fuentes_act = {a["fuente"] for a in arts}
    return {"arts": arts_p, "previos": prev_p, "pesos": pesos, "claves": comunes,
            "info": {"fuentes_panel": len({f for f, _ in comunes}), "fuentes_activas": len(fuentes_act),
                     "cobertura_actual": round(len(arts_p) / len(arts), 2) if arts else 0,
                     "cobertura_previa": round(len(prev_p) / len(previos), 2) if previos else 0,
                     "canales": canales}}


def confiable(info: dict, fecha: dt.date | None = None) -> tuple[bool, str]:
    """(si se puede comparar con la semana anterior, motivo si no)."""
    cfg = ajustes()
    c = cfg.get("comparacion") or {}
    fecha = fecha or hoy()
    hasta = (cfg.get("en_revision_hasta") or {}).get("comparacion")
    if "comparacion" in (cfg.get("en_revision") or []) or (hasta and fecha.isoformat() < str(hasta)):
        return False, (f"la comparación con la semana anterior está en revisión hasta el {hasta}" if hasta
                       else "la comparación con la semana anterior está en revisión")
    if not info.get("cobertura_previa"):
        return False, "no hay datos de la semana anterior"
    if info["cobertura_actual"] < c.get("min_cobertura", 0.7) or info["cobertura_previa"] < c.get("min_cobertura", 0.7):
        return False, (f"las fuentes que publicaron las dos semanas cubren solo {round(100 * min(info['cobertura_actual'], info['cobertura_previa']))} % "
                       "de lo publicado")
    if info["fuentes_activas"] and info["fuentes_panel"] / info["fuentes_activas"] < c.get("min_fuentes", 0.6):
        return False, f"solo {info['fuentes_panel']} de {info['fuentes_activas']} fuentes publicaron las dos semanas"
    lo, hi = c.get("razon_volumen", [0.5, 2.0])
    for canal, x in sorted(info.get("canales", {}).items(), key=lambda kv: -kv[1]["parte"]):
        if x["parte"] >= c.get("parte_canal", 0.15) and x["razon"] is not None and not lo <= x["razon"] <= hi:
            return False, (f"{_NOMBRE.get(canal, canal)} se recolectó muy distinto entre las dos semanas "
                           f"({x['previa']:,} y {x['actual']:,} publicaciones de las mismas fuentes)".replace(",", "."))
    return True, ""


_NOMBRE = {"instagram": "Instagram", "google": "Google Noticias", "youtube": "YouTube", "rss": "los feeds",
           "sitio": "los sitios propios", "gdelt": "GDELT"}
