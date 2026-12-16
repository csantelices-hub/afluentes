"""Consulta Google Trends (índice 0–100) para Chile y sus regiones.

Usa pytrends, que no es oficial: Google a veces lo bloquea por un rato. Si
falla, se conservan los últimos valores conocidos y el dashboard lo avisa.
"""
from __future__ import annotations

import time

from .comun import DATOS, escribir_json, hoy, leer_json, log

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


def pico_serie(serie: list[tuple[str, int]], tope: float = 20) -> dict:
    """Cuántas veces el pico de los últimos 7 días supera el nivel habitual del término (mediana de las
    8 semanas anteriores), y lo mismo una semana antes. Sin búsquedas suficientes (todo en 0) da None."""
    vals = [v for _, v in serie]

    def veces(fin: int):
        semana, antes = vals[fin - 7: fin], vals[max(0, fin - 63): fin - 7]
        if len(semana) < 7 or len(antes) < 14:
            return None
        pico = max(semana)
        if pico == 0:
            return None
        habitual = sorted(antes)[len(antes) // 2]
        return round(min(tope, pico / max(habitual, 1)), 1)

    n = len(vals)
    return {"indice": veces(n), "anterior": veces(n - 7), "sin_volumen": bool(vals) and max(vals[-7:] or [0]) == 0}


def semanal(serie: list[tuple[str, int]], semanas: int = 8) -> list[int]:
    vals = [v for _, v in serie]
    return [round(sum(vals[len(vals) - 7 * (k + 1): len(vals) - 7 * k]) / 7) for k in range(semanas)][::-1] if len(vals) >= 7 * semanas else []


def consultar(terminos: list[str], cliente: Trends | None = None, solos: set[str] | None = None) -> dict:
    """Devuelve {termino: {serie, regiones}} y guarda lo obtenido. Lo que falle se toma del día anterior.
    Los términos en `solos` se consultan de a uno: si van en grupo, Google pone en 100 al más buscado del
    grupo y aplasta a los demás."""
    solos = solos or set()
    previo = leer_json(CACHE, {"terminos": {}})["terminos"]
    salida, frescos = {}, 0
    try:
        cliente = cliente or Trends()
    except Exception as exc:
        log.warning("pytrends no disponible: %s", exc)
        cliente = None
    unicos = [t for t in dict.fromkeys(t.strip() for t in terminos) if t]
    series: dict = {}
    if cliente:
        for t in [t for t in unicos if t in solos]:
            series.update(cliente.serie([t]))
        grupo = [t for t in unicos if t not in solos]
        for i in range(0, len(grupo), 5):
            series.update(cliente.serie(grupo[i:i + 5]))
    for t in unicos:
        dato = {"serie": series.get(t), "regiones": cliente.regiones(t) if cliente else {}}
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
