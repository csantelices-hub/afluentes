"""Junta todo en site/data/latest.json (lo que lee el dashboard) y guarda el historial."""
from __future__ import annotations

from .comun import DATOS, SITIO, ajustes, escribir_json, leer_json, marcos, nichos

COLORES = {
    "ambientalismo": "#2E7D32", "futbol": "#0B7A75", "farandula": "#C2337A", "humor": "#D9600F",
    "finanzas": "#8E44AD", "hogar": "#1D5FD1", "salud": "#C0392B", "mascotas": "#B9770E",
    "jovenes": "#E0457B", "regiones": "#B38600", "pueblos": "#6D4C41", "tecnologia": "#7A4FD6",
    "fe": "#5D6D7E", "derecha": "#1F3A93", "izquierda": "#A93226", "medios": "#455A64",
}


def avisos(estado_fuentes: dict, estado_trends: dict, uso_marcos: dict, n_titulares: int, total_fuentes: int,
           estado_ig: dict | None = None) -> list[dict]:
    salida = []
    caidas = estado_fuentes.get("fuentes_sin_datos", [])
    if caidas:
        regionales = sorted({c["fuente"] for c in caidas if c["nicho"] == "regiones"})
        n = len({c["fuente"] for c in caidas})
        txt = (f"{n} de {total_fuentes} fuentes que suelen traer datos no trajeron nada en algún canal en la última "
               "recolección, o su lectura falló (detalle en «Estado de las fuentes»). Las que publican poco y no "
               "aparecieron ese día no cuentan: es lo normal para ellas.")
        if regionales:
            txt += " Entre ellas, medios regionales (" + ", ".join(regionales[:4]) + "): los resultados por región pueden estar subestimados."
        salida.append({"tipo": "fuentes", "texto": txt, "detalle": caidas})
    cob = [m for m in (leer_json(DATOS / "estado" / "cobertura.json", {}).get("medios") or []) if m["pct"] < 60]
    if cob:
        salida.append({"tipo": "fuentes", "texto": "Medios donde llega menos del 60 % de lo que publican (prueba semanal contra su propio feed): "
                       + ", ".join(f"{m['fuente']} ({m['pct']} %)" for m in cob[:5]) + "."})
    g = estado_fuentes.get("google") or {}
    if g.get("consultadas") and g.get("fallidas", 0) > 0.5 * g["consultadas"]:
        salida.append({"tipo": "fuentes", "texto": f"Google Noticias no respondió en la última recolección ({g['fallidas']} de "
                       f"{g['consultadas']} fuentes sin respuesta): faltan las noticias de ese día de muchos medios; "
                       "los días anteriores sí están."})
    bruscas = estado_fuentes.get("caidas_bruscas") or []
    if bruscas:
        salida.append({"tipo": "fuentes", "texto": f"{len(bruscas)} fuentes trajeron mucho menos que su promedio (bajaron más de 70 %): "
                       + ", ".join(bruscas[:5]) + ("…" if len(bruscas) > 5 else "") + ". Puede que algo se haya roto en su lectura."})
    if estado_trends and estado_trends.get("frescos", 0) < estado_trends.get("consultados", 0):
        faltan = estado_trends["consultados"] - estado_trends["frescos"]
        salida.append({"tipo": "trends", "texto": f"Google Trends no respondió para {faltan} términos: se muestran sus últimos valores conocidos."})
    if uso_marcos.get("fallidas"):
        salida.append({"tipo": "marcos", "texto": f"La IA falló dos veces al revisar {uso_marcos['fallidas']} narrativas "
                       "candidatas: no se publicaron. Puede faltar alguna noticia de la semana."})
    if uso_marcos.get("uniones_sin_ia"):
        salida.append({"tipo": "marcos", "texto": "La IA no respondió al decidir qué narrativas unir: se usó la regla "
                       "anterior (mismo término de búsqueda). Algunas narrativas pueden estar unidas o separadas de más."})
    if uso_marcos.get("palabras"):
        salida.append({"tipo": "marcos", "texto": f"{uso_marcos['palabras']} narrativas se nombraron y clasificaron por palabras clave, sin IA; pueden ser menos precisas."})
    if estado_ig and estado_ig.get("token_vence"):
        import datetime as _dt
        quedan = (_dt.date.fromisoformat(estado_ig["token_vence"]) - _dt.date.today()).days
        if quedan <= 10:
            salida.append({"tipo": "instagram", "texto": f"El token de Instagram vence en {max(quedan, 0)} días "
                           f"({estado_ig['token_vence']}): hay que renovarlo y actualizar el secreto IG_TOKEN."})
    if estado_ig and estado_ig.get("acceso_vence"):
        import datetime as _dt
        quedan = (_dt.date.fromisoformat(estado_ig["acceso_vence"]) - _dt.date.today()).days
        if quedan <= 14:
            salida.append({"tipo": "instagram", "texto": f"El permiso de Meta para leer datos de Instagram vence en "
                           f"{max(quedan, 0)} días ({estado_ig['acceso_vence']}), aunque el token no venza: hay que volver "
                           "a autorizar la app con la cuenta de @siguealchungungo y actualizar el secreto IG_TOKEN."})
    if estado_ig and estado_ig.get("error"):
        salida.append({"tipo": "instagram", "texto": "Instagram no respondió (puede que el token haya vencido): " + estado_ig["error"][:120]})
    if n_titulares < 300:
        salida.append({"tipo": "pocos", "texto": f"Esta semana hay solo {n_titulares} titulares analizados; mirar los resultados con cautela."})
    return salida


def publico(r: dict) -> dict:
    return {k: v for k, v in r.items() if not k.startswith("_")}


def construir(datos: dict) -> dict:
    cfg = ajustes()
    salida = {
        "generado": datos["fecha"],
        "ajustes": {k: cfg[k] for k in ("min_fuentes_por_nicho", "trasciende", "confianza", "ventana_dias")} | {"en_revision": cfg.get("en_revision") or [],
                                                                                                                    "nichos_sin_alcance": cfg.get("nichos_sin_alcance") or []},
        "nichos_info": {k: {"nombre": v["nombre"], "grupo": v.get("grupo", ""), "color": COLORES.get(k, "#5B6672")}
                        for k, v in nichos().items()},
        "marcos_info": {m["id"]: m["nombre"] for m in marcos()},
        "kpis": datos["kpis"],
        "avisos": datos["avisos"],
        "lectura": datos["lectura"],
        "narrativas": [publico(r) for r in datos["narrativas"]],
        "temas_fijos": datos["temas_fijos"],
        "nichos": datos["nichos"],
        "brechas": datos["brechas"],
        "fuentes_puente": datos["fuentes_puente"],
        "cuenta_propia_activa": bool(cfg.get("cuenta_propia", False)),
        "cuenta_propia": datos.get("cuenta_propia"),
        "salud_fuentes": datos.get("salud_fuentes", []),
        "agenda": datos.get("agenda"),
        "actores": datos.get("actores", []),
        "comparacion": datos.get("comparacion"),
        "uso_ia": datos.get("uso_ia"),
    }
    escribir_json(DATOS / "historial" / f"{datos['fecha']}.json", salida)
    escribir_json(SITIO / "data" / "latest.json", salida)
    fechas = sorted(p.stem for p in (DATOS / "historial").glob("*.json"))[-60:]
    for f in fechas:  # copia el historial reciente al sitio para el selector de semana
        escribir_json(SITIO / "data" / "historial" / f"{f}.json", leer_json(DATOS / "historial" / f"{f}.json"))
    escribir_json(SITIO / "data" / "historial.json", fechas[::-1])
    return salida
