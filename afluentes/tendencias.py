"""Consulta Google Trends (índice 0–100) para Chile y sus regiones.

Usa pytrends, que no es oficial: Google a veces lo bloquea por un rato. Si
falla, se conservan los últimos valores conocidos y el dashboard lo avisa.
"""
from __future__ import annotations

import time

from .comun import DATOS, ajustes, escribir_json, hoy, leer_json, log, normalizar

REGIONES = [
    ("CL-AP", "Arica y Parinacota"), ("CL-TA", "Tarapacá"), ("CL-AN", "Antofagasta"), ("CL-AT", "Atacama"),
    ("CL-CO", "Coquimbo"), ("CL-VS", "Valparaíso"), ("CL-RM", "Metropolitana"), ("CL-LI", "O'Higgins"),
    ("CL-ML", "Maule"), ("CL-NB", "Ñuble"), ("CL-BI", "Biobío"), ("CL-AR", "La Araucanía"),
    ("CL-LR", "Los Ríos"), ("CL-LL", "Los Lagos"), ("CL-AI", "Aysén"), ("CL-MA", "Magallanes"),
]
CACHE = DATOS / "tendencias" / "ultimo.json"


class Trends:
    def __init__(self, pausa: float = 6.0):
        from pytrends.request import TrendReq
        self.pt = TrendReq(hl="es-CL", tz=180, timeout=(10, 30))
        self.pausa = pausa
        self.fallos = 0

    def _intentar(self, fn, *args, **kw):
        if self.fallos >= 3:  # Google nos bloqueó por hoy: no insistir
            return None
        for intento in range(3):
            try:
                res = fn(*args, **kw)
                time.sleep(self.pausa)
                return res
            except Exception as exc:
                log.warning("Google Trends (intento %s): %s", intento + 1, exc)
                time.sleep(self.pausa * (intento + 2) * 2)
        self.fallos += 1
        return None

    def serie(self, terminos: list[str]) -> dict[str, list[tuple[str, int]]]:
        """Serie diaria de los últimos 3 meses, por término (máx. 5 por consulta)."""
        def pedir():
            self.pt.build_payload(terminos, timeframe="today 3-m", geo="CL")
            return self.pt.interest_over_time()
        df = self._intentar(pedir)
        if df is None or df.empty:
            return {}
        if "isPartial" in df:  # el último día suele venir incompleto: se descarta para no leer una caída falsa
            df = df[~df["isPartial"].astype(bool)]
        return {t: [(i.date().isoformat(), int(v)) for i, v in df[t].items()] for t in terminos if t in df}

    def regiones(self, termino: str) -> dict[str, int]:
        """Índice por región de los últimos 7 días (100 = región donde más pesó)."""
        def pedir():
            self.pt.build_payload([termino], timeframe="now 7-d", geo="CL")
            return self.pt.interest_by_region(resolution="REGION", inc_low_vol=True, inc_geo_code=True)
        df = self._intentar(pedir)
        if df is None or df.empty or termino not in df:
            return {}
        return {str(cod): int(v) for cod, v in zip(df["geoCode"], df[termino])}


def resumen_serie(serie: list[tuple[str, int]]) -> dict:
    """Índice de la semana (promedio de los últimos 7 días) y el de la semana anterior."""
    vals = [v for _, v in serie]
    if len(vals) < 14:
        return {"indice": None, "anterior": None}
    return {"indice": round(sum(vals[-7:]) / 7), "anterior": round(sum(vals[-14:-7]) / 7)}


def pico_serie(serie: list[tuple[str, int]], tope: float = 20, ancla: list[tuple[str, int]] | None = None,
               min_volumen: float = 0.1, piso: float = 0.05) -> dict:
    """Cuánto se buscó el término en su día de más búsquedas de los últimos 7 días, medido en «veces lo que se busca
    el término de referencia» (`ancla`, consultado junto a él en la misma escala), y lo mismo una semana antes.

    Antes se comparaba el pico con el nivel habitual del propio término. Pero casi todas las narrativas son hechos
    nuevos, sin búsquedas previas: su nivel habitual es cero y cualquier pico daba el máximo (×20), así que no se
    podían comparar entre sí. Medir contra la referencia sí ordena: ×1 = se buscó tanto como «horóscopo» un día normal.
    - Si el pico no llega a `min_volumen` veces la referencia, son pocas búsquedas y no se calcula.
    - `nuevo`: el término casi no se buscaba antes (nivel habitual bajo `piso` veces la referencia).
    - `alza`: cuántas veces supera su propio nivel habitual, solo para términos que ya se buscaban.
    - La referencia es el promedio de todos sus días (no la mediana): cuando el término es muy buscado, Google la
      comprime a valores chicos y el promedio pierde menos precisión que un solo valor redondeado.
    Sin referencia (datos antiguos) no se calcula: no hay cómo ponerlo en la misma escala."""
    vals = [v for _, v in serie]
    ref_vals = [v for _, v in (ancla or [])]
    ref = sum(ref_vals) / len(ref_vals) if ref_vals and sum(ref_vals) > 0 else None

    def medir(fin: int) -> dict:
        semana, antes = vals[max(0, fin - 7): fin], vals[max(0, fin - 63): max(0, fin - 7)]
        vacio = {"volumen": None, "nuevo": False, "alza": None}
        if ref is None or len(semana) < 7 or len(antes) < 14:
            return vacio
        pico = max(semana)
        if pico == 0 or pico < min_volumen * ref:
            return vacio
        habitual = sorted(antes)[len(antes) // 2]
        nuevo = habitual < piso * ref
        return {"volumen": round(min(tope, pico / ref), 1 if pico / ref >= 1 else 2), "nuevo": nuevo,
                "alza": None if nuevo else round(min(tope, pico / habitual), 1)}

    n = len(vals)
    ahora, antes = medir(n), medir(n - 7)
    ultimo = max(vals[-7:] or [0])
    sin_volumen = bool(vals) and ref is not None and (ultimo == 0 or ultimo < min_volumen * ref)
    return {"indice": ahora["volumen"], "anterior": antes["volumen"], "nuevo": ahora["nuevo"], "alza": ahora["alza"],
            "sin_volumen": sin_volumen, "con_referencia": ref is not None}


def semanal(serie: list[tuple[str, int]], semanas: int = 8) -> list[int]:
    vals = [v for _, v in serie]
    return [round(sum(vals[len(vals) - 7 * (k + 1): len(vals) - 7 * k]) / 7) for k in range(semanas)][::-1] if len(vals) >= 7 * semanas else []


def consultar(terminos: list[str], cliente: Trends | None = None, solos: set[str] | None = None) -> dict:
    """Devuelve {termino: {serie, regiones}} y guarda lo obtenido. Lo que falle se toma del día anterior.
    Los términos en `solos` se consultan de a uno: si van en grupo, Google pone en 100 al más buscado del
    grupo y aplasta a los demás."""
    solos = {t.strip() for t in (solos or set())}  # antes un espacio de más hacía que el término fuera en grupo
    ancla = (ajustes().get("trends_ancla") or "horoscopo").strip()
    previo = leer_json(CACHE, {"terminos": {}})["terminos"]
    salida, frescos = {}, 0
    try:
        cliente = cliente or Trends()
    except Exception as exc:
        log.warning("pytrends no disponible: %s", exc)
        cliente = None
    unicos = [t for t in dict.fromkeys(t.strip() for t in terminos) if t]
    series: dict = {}
    anclas: dict = {}
    if cliente:
        for t in [t for t in unicos if t in solos]:
            # Cada narrativa va junto a la referencia, en la misma escala: así se sabe si hay volumen real.
            par = cliente.serie([t] if normalizar(t) == normalizar(ancla) else [t, ancla])
            if t in par:
                series[t] = par[t]
                anclas[t] = par.get(ancla)
        grupo = [t for t in unicos if t not in solos]
        for i in range(0, len(grupo), 5):
            series.update(cliente.serie(grupo[i:i + 5]))
    for t in unicos:
        dato = {"serie": series.get(t), "ancla": anclas.get(t), "regiones": cliente.regiones(t) if cliente else {}}
        if dato["serie"]:
            frescos += 1
        else:
            dato = previo.get(t, {"serie": [], "regiones": {}}) | {"viejo": True}
        if not dato.get("regiones") and t in previo:
            dato["regiones"] = previo[t].get("regiones", {})
        salida[t] = dato
    escribir_json(CACHE, {"fecha": hoy().isoformat(), "terminos": previo | salida})
    estado = {"fecha": hoy().isoformat(), "consultados": len(unicos), "frescos": frescos}
    escribir_json(DATOS / "estado" / "tendencias.json", estado)
    log.info("Google Trends: %s de %s términos actualizados", frescos, len(unicos))
    return salida
