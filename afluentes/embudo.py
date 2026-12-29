"""Embudo de cada corrida: cuántas publicaciones y narrativas pasan por cada etapa, comparado con lo habitual.

Cada etapa avisaba sola, pero nada miraba el flujo completo: la acción de GDELT marcó «éxito» con 990 de 1.025
consultas vacías, y la minuta cayó a la plantilla por un control mal hecho; las dos cosas se vieron por casualidad
(revisión del 28-dic-2026). Ahora cada corrida diaria guarda su embudo en estado/embudo.json y, si una etapa se aleja
mucho de su mediana de las corridas anteriores, queda un aviso en el tablero (tipo «embudo») y en el log.
"""
from __future__ import annotations

import statistics

from .comun import DATOS, leer_json, escribir_json, log

RUTA = DATOS / "estado" / "embudo.json"
GUARDAR = 60          # corridas que se guardan
COMPARAR = 14         # corridas anteriores contra las que se compara
MINIMO_HISTORIA = 5   # con menos corridas guardadas no se avisa (no hay «habitual» todavía)

# Etapas, en orden, con su nombre para el aviso y qué cambio se avisa: «baja» si cae bajo la mitad de lo habitual,
# «sube» si pasa del doble (el filtro de ruido que de pronto bota el doble es tan sospechoso como una caída).
ETAPAS = {
    "guardadas_ayer": ("publicaciones guardadas ayer (medios, sitios y YouTube)", "baja"),
    "descartadas_filtro": ("titulares descartados por el filtro de ruido", "sube"),
    "semana": ("publicaciones de la semana", "baja"),
    "fuentes_activas": ("fuentes con publicaciones en la semana", "baja"),
    "por_ia_pct": ("porcentaje de publicaciones con tema asignado por la IA", "baja"),
    "grupos": ("grupos de titulares parecidos", "baja"),
    "candidatas": ("narrativas candidatas revisadas por la IA", "baja"),
    "quedaron_ia": ("candidatas que la IA confirmó", "baja"),
    "publicadas": ("narrativas publicadas", "baja"),
    "trends_frescos": ("términos con respuesta de Google Trends", "baja"),
}


def revisar(etapas: dict, historia: dict) -> list[str]:
    """Etapas que se alejan de su mediana de las últimas COMPARAR corridas: texto de cada problema."""
    previas = [historia[k] for k in sorted(historia)[-COMPARAR:]]
    problemas = []
    for clave, (nombre, sentido) in ETAPAS.items():
        valor = etapas.get(clave)
        valores = [p[clave] for p in previas if isinstance(p.get(clave), (int, float))]
        if valor is None or len(valores) < MINIMO_HISTORIA:
            continue
        habitual = statistics.median(valores)
        if sentido == "baja" and habitual > 0 and valor < 0.5 * habitual:
            problemas.append(f"{nombre}: {valor:g}, menos de la mitad de lo habitual ({habitual:g})")
        elif sentido == "sube" and habitual > 0 and valor > 2 * habitual:
            problemas.append(f"{nombre}: {valor:g}, más del doble de lo habitual ({habitual:g})")
    return problemas


def _desde_historial() -> dict:
    """Las etapas que se pueden sacar de los tableros ya publicados (data/historial), para no esperar cinco corridas
    antes de poder avisar. Solo las que el tablero guarda; las demás se llenan con las corridas nuevas."""
    salida = {}
    for ruta in sorted((DATOS / "historial").glob("*.json"))[-COMPARAR:]:
        d = leer_json(ruta, {})
        k, ag = d.get("kpis") or {}, d.get("agenda") or {}
        etapas = {"semana": k.get("titulares"), "fuentes_activas": k.get("fuentes_activas"),
                  "por_ia_pct": round(ag["por_ia"]) if isinstance(ag.get("por_ia"), (int, float)) else None,
                  "publicadas": len(d.get("narrativas") or []) or None}
        salida[ruta.stem] = {c: v for c, v in etapas.items() if v is not None}
    return salida


def registrar(fecha: str, etapas: dict, minuta: dict | None = None) -> list[dict]:
    """Guarda el embudo de la corrida y devuelve los avisos para el tablero."""
    historia = leer_json(RUTA, {})
    if len(historia) < MINIMO_HISTORIA:
        historia = _desde_historial() | historia
    historia.pop(fecha, None)  # una corrida repetida el mismo día no se compara consigo misma
    problemas = revisar(etapas, historia)
    if minuta and minuta.get("por") != "ia":
        problemas.append("la minuta de la semana salió de la plantilla, no de la IA"
                         + (f" ({minuta['motivo']})" if minuta.get("motivo") else ""))
    historia[fecha] = etapas
    escribir_json(RUTA, dict(sorted(historia.items())[-GUARDAR:]))
    log.info("Embudo: %s", ", ".join(f"{k} {v}" for k, v in etapas.items()))
    for p in problemas:
        log.warning("Embudo fuera de lo habitual: %s", p)
    if not problemas:
        return []
    return [{"tipo": "embudo", "texto": "Una etapa de la corrida se salió de lo habitual: " + "; ".join(problemas)
             + ". Revisar el log de la corrida antes de leer las cifras de hoy.", "detalle": problemas}]
