"""Revisión puntual: ¿cada fuente publicó algo en las últimas semanas?

Para cada fuente de config/nichos.yaml busca su publicación más reciente dentro de
`dias` (14 por defecto) en todos sus canales:

- web: su RSS propio si lo tiene; si no, Google Noticias. Si Google no trae nada,
  revisa si el sitio responde y si tiene un feed propio (/feed, /rss) con fechas.
  Un sitio que Google no indexa no está necesariamente inactivo.
- youtube: el feed público del canal.
- instagram: Business Discovery (necesita IG_TOKEN; solo cuentas de empresa o creador).

Escribe data/estado/actividad_fuentes.json y .csv con una fila por fuente.

Uso: python -m afluentes.revisar_fuentes [dias]
"""
from __future__ import annotations

import csv
import datetime as dt
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from .comun import DATOS, escribir_json, hoy, leer_json, log
from .recolectar_medios import (CABECERAS, SALUD, _en_paralelo, _feed, _fecha, _google_consulta, google_lote,
                                todas_las_fuentes, youtube)

CANALES = ("web", "instagram", "youtube")


def _mas_reciente(items: list[dict]) -> str | None:
    return max((i["fecha"] for i in items), default=None)


def _sitio(dominio: str, limite: str) -> dict:
    """Para fuentes que Google no trajo: ¿el sitio responde? ¿tiene un feed propio con fechas?"""
    base = f"https://{dominio.rstrip('/')}"
    try:
        r = requests.get(base, headers=CABECERAS, timeout=10, allow_redirects=True)
        if r.status_code >= 400:
            return {"estado": f"el sitio responde con error {r.status_code}"}
    except requests.RequestException as exc:
        return {"estado": f"el sitio no responde ({type(exc).__name__})"}
    for ruta in ("/feed/", "/rss", "/feed.xml", "/rss.xml", "/index.xml"):
        try:
            feed = _feed(base + ruta, rapido=True)
        except Exception:
            continue
        fechas = [_fecha(e) for e in feed.entries if e.get("published_parsed") or e.get("updated_parsed")]
        if fechas:
            ultima = max(fechas)
            return {"ultima": ultima if ultima >= limite else None, "ultima_vista": ultima, "rss": base + ruta,
                    "estado": "activa (feed propio)" if ultima >= limite else "sin publicaciones recientes (feed propio)"}
    return {"estado": "el sitio responde, pero Google Noticias no lo encuentra y no tiene feed"}


def sin_datos_web(dias: int) -> set[str]:
    """Fuentes con sitio web que no han traído titulares por la web en los últimos `dias` (según salud_fuentes)."""
    limite = (hoy() - dt.timedelta(days=dias)).isoformat()
    salud = leer_json(SALUD, {})
    return {f["nombre"] for _, f in todas_las_fuentes() if (f.get("dominio") or f.get("rss"))
            and (((salud.get(f["nombre"]) or {}).get("canales") or {}).get("web") or {}).get("ultimo_dato", "") < limite}


def revisar(dias: int = 14, solo: set[str] | None = None) -> list[dict]:
    limite = (hoy() - dt.timedelta(days=dias)).isoformat()
    fuentes = [(nid, f) for nid, f in todas_las_fuentes() if solo is None or f["nombre"] in solo]
    res = {f["nombre"]: {"nicho": nid, "fuente": f["nombre"]} for nid, f in fuentes}

    # 1. Web: RSS propio, en paralelo y sin esperar mucho a los sitios que no responden
    con_rss = [f for _, f in fuentes if f.get("rss")]

    def leer_rss(f):
        return [_fecha(e) for e in _feed(f["rss"], rapido=True).entries]
    for f, (fechas, error) in zip(con_rss, _en_paralelo(leer_rss, con_rss)):
        if error:
            res[f["nombre"]]["web"] = {"estado": f"el RSS falló ({error.split(':')[0]})"}
            continue
        u = max(fechas, default=None)
        res[f["nombre"]]["web"] = {"ultima": u if u and u >= limite else None, "ultima_vista": u,
                                   "estado": "activa (RSS)" if u and u >= limite else "sin publicaciones recientes (RSS)"}

    # 2. Web: Google Noticias, en lotes
    pendientes = [(nid, f) for nid, f in fuentes if f.get("dominio") and "web" not in res[f["nombre"]]]
    simples = [x for x in pendientes if "/" not in x[1]["dominio"]]
    con_ruta = [x for x in pendientes if "/" in x[1]["dominio"]]
    for i in range(0, len(simples), 6):
        lote = simples[i:i + 6]
        try:
            # Sin dividir: para la fecha más reciente basta la primera consulta (con 30 días, dividir día por día
            # eran cientos de consultas y Google bloqueaba la revisión entera: 22-dic-2026).
            por_dom = google_lote([f["dominio"] for _, f in lote], dias, dividir=False)
        except Exception as exc:
            log.warning("Google Noticias (lote %s): %s", i // 6, exc)
            por_dom = {}
        for _, f in lote:
            u = _mas_reciente(por_dom.get(f["dominio"], []))
            if u:
                res[f["nombre"]]["web"] = {"ultima": u, "estado": "activa (Google Noticias)"}
        time.sleep(1.5)
    for _, f in con_ruta:
        try:
            u = _mas_reciente(_google_consulta(f"site:{f['dominio']} when:{dias}d"))
            if u:
                res[f["nombre"]]["web"] = {"ultima": u, "estado": "activa (Google Noticias)"}
        except Exception as exc:
            log.warning("Google Noticias %s: %s", f["dominio"], exc)
        time.sleep(1)
    log.info("Web: Google Noticias revisado")

    # 3. Web: las que Google no trajo, directo al sitio (en paralelo, son sitios distintos)
    sin_web = [f for _, f in fuentes if f.get("dominio") and "web" not in res[f["nombre"]]]
    with ThreadPoolExecutor(max_workers=8) as ex:
        for f, r in zip(sin_web, ex.map(lambda f: _sitio(f["dominio"], limite), sin_web)):
            res[f["nombre"]]["web"] = r
    log.info("Web: %s sitios revisados directamente", len(sin_web))

    # 4. YouTube
    for _, f in fuentes:
        if not f.get("youtube"):
            continue
        try:
            u = _mas_reciente(youtube(f["youtube"], 3650))  # todo el feed, para saber la última aunque sea antigua
            res[f["nombre"]]["youtube"] = {"ultima": u if u and u >= limite else None, "ultima_vista": u,
                                           "estado": "activa" if u and u >= limite else "sin videos recientes"}
        except Exception as exc:
            res[f["nombre"]]["youtube"] = {"estado": f"no se encontró el canal ({type(exc).__name__})"}
        time.sleep(0.5)

    # 5. Instagram
    try:
        from .instagram import Graph, limpiar
        g = Graph()
    except Exception as exc:
        g = None
        log.info("Instagram no se revisa: %s", exc)
    for _, f in fuentes:
        if not f.get("instagram"):
            continue
        if g is None:
            res[f["nombre"]]["instagram"] = {"estado": "no revisado (falta el token)"}
            continue
        try:
            d = g.get(g.yo, fields=f"business_discovery.username({f['instagram']}){{media.limit(5){{timestamp}}}}")
            fechas = [m["timestamp"][:10] for m in (d["business_discovery"].get("media") or {}).get("data", [])]
            u = max(fechas, default=None)
            res[f["nombre"]]["instagram"] = {"ultima": u if u and u >= limite else None, "ultima_vista": u,
                                             "estado": "activa" if u and u >= limite else "sin publicaciones recientes"}
        except Exception as exc:
            res[f["nombre"]]["instagram"] = {"estado": "no se pudo leer: cuenta personal, inexistente o con otro nombre "
                                                       f"({limpiar(exc)[:60]})"}
        time.sleep(1)

    # Resumen por fuente
    filas = []
    for r in res.values():
        canales = {c: r[c] for c in CANALES if c in r}
        ultimas = [v["ultima"] for v in canales.values() if v.get("ultima")]
        vistas = [v.get("ultima_vista") or v.get("ultima") for v in canales.values() if v.get("ultima_vista") or v.get("ultima")]
        if ultimas:
            estado = "Activa"
        elif vistas:
            estado = f"Sin publicaciones en {dias} días"
        elif any("Google Noticias no lo encuentra" in v["estado"] for v in canales.values()):
            estado = "Por revisar a mano"
        elif canales:
            estado = "No se encontró"
        else:
            estado = "Sin canales"
        filas.append({"fuente": r["fuente"], "nicho": r["nicho"], "estado": estado,
                      "ultima_publicacion": max(ultimas or vistas, default=""),
                      "detalle": " · ".join(f"{c}: {v['estado']}" for c, v in canales.items()),
                      "rss_encontrado": (canales.get("web") or {}).get("rss", "")})
    return filas


def main() -> None:
    dias = int(sys.argv[1]) if len(sys.argv) > 1 else 14
    # --sin-datos: solo las fuentes con sitio web que no trajeron titulares por la web en esos días
    solo = sin_datos_web(dias) if "--sin-datos" in sys.argv else None
    if solo is not None:
        log.info("Se revisan solo %s fuentes sin titulares web en %s días", len(solo), dias)
    filas = revisar(dias, solo)
    salida = DATOS / "estado" / "actividad_fuentes"
    escribir_json(salida.with_suffix(".json"), {"fecha": hoy().isoformat(), "dias": dias, "fuentes": filas})
    with open(salida.with_suffix(".csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    resumen: dict[str, int] = {}
    for f in filas:
        resumen[f["estado"]] = resumen.get(f["estado"], 0) + 1
    log.info("Revisión de %s fuentes: %s", len(filas), resumen)


if __name__ == "__main__":
    main()
