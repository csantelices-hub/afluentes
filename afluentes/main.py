"""Corrida diaria completa: recolectar → narrativas → marcos → búsquedas → métricas → lectura → sitio.

Uso:
    python -m afluentes.main            # corrida diaria normal
    python -m afluentes.main --sin-red  # recalcula con los datos ya guardados (sin recolectar ni Trends)
    python -m afluentes.main --lectura  # fuerza a reescribir la lectura de la semana
"""
from __future__ import annotations

import argparse
import os
import json
import statistics
from collections import Counter

from . import actores, agenda, comparacion, construir_sitio, instagram, lectura, marcos, metricas, narrativas, recolectar_medios, tendencias
from .comun import DATOS, ajustes, articulos_recientes, cifrar_guardados, escribir_json, guardar_uso, hoy, leer_json, log, temas_fijos


def correr(con_red: bool = True, forzar_lectura: bool = False, fecha=None, publicar_igual: bool = False) -> dict:
    cfg = ajustes()
    fecha = fecha or hoy()
    estado_ig = {"activo": False}
    cifradas = cifrar_guardados()
    if cifradas:
        log.info("Privacidad: %s publicaciones de Instagram guardadas quedaron cifradas", cifradas)
    if con_red:
        recolectar_medios.recolectar()
        estado_ig = instagram.correr()
        if fecha.weekday() == 0:  # los lunes: ¿cuánto de lo que publican los medios grandes llega de verdad?
            try:
                recolectar_medios.cobertura()
            except Exception as exc:
                log.warning("No se pudo medir la cobertura: %s", exc)
    estado_fuentes = leer_json(DATOS / "estado" / "fuentes.json", {})

    # Primero el tema de agenda de cada publicación: las narrativas se buscan dentro de cada tema.
    arts = articulos_recientes(cfg["ventana_dias"], fecha)
    previos = articulos_recientes(cfg["ventana_dias"], fecha.fromordinal(fecha.toordinal() - cfg["ventana_dias"]))
    agenda.clasificar(arts + previos)

    previas = []  # grupos juntados antes de la IA (titulares casi iguales): se anotan para la revisión semanal
    todas = marcos.fusionar(narrativas.detectar(fecha, arts, previos), registro=previas)
    divisiones = []  # grupos gigantes separados por hecho antes de la IA (Cata, 28-dic-2026)
    todas = narrativas.dividir_grandes(todas, previos, registro=divisiones)
    # Se revisan algunas de más: la IA descarta las que son mezclas sin una noticia común.
    candidatas = narrativas.candidatas(todas, cfg["max_narrativas"] + cfg.get("narrativas_extra", 8),
                                       cfg.get("narrativas_tope_tema"), cfg.get("narrativas_tope", 3))
    uso = marcos.clasificar(candidatas)
    sobrantes = uso.pop("sobrantes", [])
    # Por qué quedó o se descartó cada candidata: para la revisión semanal y para auditar a la IA.
    uniones = []
    top = marcos.unir_repetidas([n for n in candidatas if not n.get("descartar")], uniones)
    # Si al unir repetidas o descartar mezclas quedaron menos de las que se muestran, se revisan más: las siguientes
    # candidatas y los grupos que se forman con lo que la IA sacó de los grupos revisados (el 24-dic quedaron 9
    # porque el Mapocho llegó partido en 6). Como máximo narrativas_relleno llamadas más.
    falta = cfg["max_narrativas"] - len(top)
    if falta > 0:
        revisadas = {id(n) for n in candidatas}
        pool = [n for n in todas if id(n) not in revisadas] + narrativas.reagrupar(sobrantes, previos)
        pool.sort(key=lambda n: len({a["fuente"] for a in n["articulos"]}), reverse=True)
        # Solo historias distintas de las que ya quedaron: una parecida (similitud ≥ union_contenido.dudar) terminaría
        # unida a una de ellas y no llena nada (el 25-dic, 5 de 7 candidatas de relleno eran otra vez el Mapocho).
        pool = pool[:60]
        if top and pool:
            S = marcos.similitud_contenido(top + pool)[len(top):, :len(top)]
            dudar = (cfg.get("union_contenido") or {}).get("dudar", 0.15)
            pool = [n for n, fila in zip(pool, S) if fila.max() < dudar]
        # Los cupos por tema cuentan lo que quedó (el Mapocho en 6 grupos ya unidos ocupa uno, así entra El Niño),
        # salvo en los temas con cupo chico (otros, deporte…), donde cuenta todo lo revisado para no gastar en mezclas.
        topes = cfg.get("narrativas_tope_tema") or {}
        usados = Counter(n.get("tema") for n in top)
        for t, cupo in topes.items():
            if cupo <= 2:
                usados[t] = max(usados[t], sum(1 for n in candidatas if n.get("tema") == t))
        extra = narrativas.candidatas(pool, min(cfg.get("narrativas_relleno", 8), falta + 3),
                                      cfg.get("narrativas_tope_tema"), cfg.get("narrativas_tope", 3), usados)
        if extra:
            uso_extra = marcos.clasificar(extra)
            uso_extra.pop("sobrantes", None)
            for k, v in uso_extra.items():
                if k == "detalle":
                    uso.setdefault("detalle", []).extend(v)
                elif isinstance(v, int):
                    uso[k] = uso.get(k, 0) + v
            candidatas = candidatas + extra
            top = marcos.unir_repetidas(top + [n for n in extra if not n.get("descartar")], uniones, distintas=len(top))
            log.info("Faltaban %s narrativas: se revisaron %s candidatas más; quedan %s", falta, len(extra), len(top))
    # La comparación con la semana anterior se hace con los grupos ya limpios (antes se hacía con los grupos crudos).
    narrativas.semana_anterior(top, previos)
    top.sort(key=lambda n: len({a["fuente"] for a in n["articulos"]}), reverse=True)
    confirmadas = len(top)
    top = top[: cfg["max_narrativas"]]
    # Hechos distintos de un mismo caso quedan separados, agrupados bajo el caso (Cata, 28-dic-2026).
    casos = marcos.asignar_casos(top, marcos._cliente())
    uso["uniones_sin_ia"] = sum(1 for u in uniones if "sin IA" in u.get("por", ""))
    registro_ia = {"fecha": fecha.isoformat(), "candidatas": len(candidatas), "detalle": uso.pop("detalle", []),
                   "uniones": uniones, "uniones_previas": previas, "divisiones": divisiones, "casos": casos}
    escribir_json(DATOS / "estado" / "narrativas_ia.json", registro_ia)
    # Los últimos 8 días, para que la revisión semanal le muestre a Cata las decisiones dudosas de la semana.
    semana_ia = leer_json(DATOS / "estado" / "narrativas_ia_semana.json", {})
    semana_ia[fecha.isoformat()] = registro_ia
    escribir_json(DATOS / "estado" / "narrativas_ia_semana.json", dict(sorted(semana_ia.items())[-8:]))

    terminos = [n["busqueda"] for n in top if n.get("busqueda")] + [t["busqueda"] for t in temas_fijos()]
    if con_red:
        trends = tendencias.consultar(terminos, solos={n["busqueda"] for n in top if n.get("busqueda")})
    else:
        trends = leer_json(DATOS / "tendencias" / "ultimo.json", {"terminos": {}})["terminos"]
    estado_trends = leer_json(DATOS / "estado" / "tendencias.json", {}) if con_red else {}

    minimos = metricas.minimos_por_nicho(arts, cfg)
    min_narr = {n: (cfg.get("narrativa_minimo_por_nicho") or {}).get(n, cfg.get("narrativa_minimo_nicho", 2)) for n in minimos}
    # Comparación con la semana anterior: solo sobre el panel de fuentes que publicaron las dos semanas, y solo si
    # pasa el control (ver comparacion.py). Si no, los campos de la semana anterior quedan vacíos y se avisa.
    comp = comparacion.panel(arts, previos)
    comparable, motivo_comp = comparacion.confiable(comp["info"], fecha)
    if not comparable:
        log.info("Sin comparación con la semana anterior: %s", motivo_comp)
    narr = metricas.calcular_narrativas(top, trends, cfg, min_narr, panel=comp["claves"] if comparable else None)
    for r in narr:
        r["tema"] = agenda.tema_de(r["_arts"])
        r["actores"] = actores.resumen(r["_arts"], 5)["total"]
    metricas.ordenar(narr, cfg)  # con el tema ya puesto: medio ambiente y energía arriba, luego por publicaciones
    total_fuentes = sum(1 for _ in recolectar_medios.todas_las_fuentes())
    previo = leer_json(DATOS / "historial" / f"{fecha.fromordinal(fecha.toordinal() - 7).isoformat()}.json", {})

    datos = {
        "fecha": fecha.isoformat(),
        "narrativas": narr,
        "temas_fijos": metricas.calcular_temas(trends, cfg, fecha, minimos),
        "nichos": metricas.calcular_nichos(narr, arts, estado_fuentes),
        "brechas": metricas.brechas(narr),
        "fuentes_puente": metricas.fuentes_puente(narr, cfg),
        "cuenta_propia": (metricas.cuenta_propia(leer_json(DATOS / "instagram" / "propia.json"), narr)
                          if cfg.get("cuenta_propia", False) else None),
        "salud_fuentes": recolectar_medios.silenciosas(7),
        "agenda": agenda.calcular(arts, previos, minimos, comp if comparable else None),
    }
    datos["agenda"]["series"] = agenda.series(fecha)
    datos["actores"] = actores.semana(arts, previos, comp=comp if comparable else None)
    datos["comparacion"] = comp["info"] | {"confiable": comparable, "motivo": motivo_comp}
    datos["kpis"] = {
        # Narrativas que la IA confirmó como una misma noticia (sin mezclas) y que quedaron tras unir las repetidas,
        # entre los grupos más grandes revisados. Antes se contaban los grupos crudos de 5 o más fuentes (cientos,
        # con mezclas y repetidos): la versión 3 no se compara con las anteriores.
        "narrativas": confirmadas,
        "narrativas_def": 3,
        "narrativas_previas": (previo.get("kpis") or {}).get("narrativas") if comparable else None
        if (previo.get("kpis") or {}).get("narrativas_def") == 3 else None,
        "trascendieron": sum(1 for r in narr if r["cuadrante"] == "trascendio"),
        # «Trascendió» separado en dos (Cata, 28-dic-2026): el cruce de nichos se informa solo.
        "cruzaron": sum(1 for r in narr if r["cuadrante"] in ("trascendio", "conversa")),
        "nuevas_creciendo": sum(1 for r in narr if r["nueva"] and r["n_nichos"] >= 2),
        "nichos": len(datos["nichos"]),
        "fuentes": total_fuentes,
        "fuentes_activas": len({a["fuente"] for a in arts}),
        "titulares": len(arts),
        "minimos_nicho": minimos,
    }
    datos["avisos"] = construir_sitio.avisos(estado_fuentes, estado_trends, uso, len(arts), total_fuentes, estado_ig)
    if os.environ.get("AVISO_CODIGO"):  # lo deja herramientas/codigo_probado.sh si las pruebas del último cambio fallaron
        datos["avisos"].append({"tipo": "codigo", "texto": os.environ["AVISO_CODIGO"]})
    if not comparable:
        datos["avisos"].append({"tipo": "comparacion", "texto": f"No se compara con la semana anterior ({motivo_comp}): "
                                "las alzas y bajas que se mostrarían reflejarían cambios en la recolección, no en lo publicado."})
    if datos["agenda"]["por_ia"] < 50:
        datos["avisos"].append({"tipo": "agenda", "texto": f"Los temas de agenda se asignaron por palabras clave: "
                                f"{datos['agenda']['otros_pct']:.0f} % de las publicaciones quedó en «otros». Con la clave de Claude baja mucho."})
    datos["lectura"] = lectura.escribir(datos, forzar=forzar_lectura)
    datos["uso_ia"] = guardar_uso(fecha.isoformat())
    limite = cfg.get("aviso_tokens_mes")
    if limite and datos["uso_ia"]["mes_entrada"] + datos["uso_ia"]["mes_salida"] > limite:
        datos["avisos"].append({"tipo": "gasto", "texto": f"El uso de IA de este mes superó el límite de aviso "
                                f"({limite:,} tokens). Revisar el gasto en la Consola de Claude.".replace(",", ".")})
    problemas = controles(datos, uso, len(candidatas), fecha) if con_red else []
    if problemas and not publicar_igual:
        # No se publica: el tablero sigue mostrando la última corrida sana. Los datos recolectados sí se guardan.
        for p in problemas:
            log.error("Control antes de publicar: %s", p)
        return {"controles": problemas}
    salida = construir_sitio.construir(datos)
    log.info("Listo: %s narrativas (%s cruzaron a otras comunidades)", len(narr), datos["kpis"]["cruzaron"])
    return salida


# Canales que no entran al control de volumen: Instagram se lee por tandas (unas 80 cuentas por corrida, con tope
# de Meta), así que lo de un día se completa recién en las corridas siguientes y el «ayer» siempre se ve bajo.
CANALES_SIN_CONTROL = {"instagram"}


def _guardados(dia, fuentes: set[str] | None = None) -> int:
    """Publicaciones guardadas con fecha `dia`, sin los canales que llegan atrasados. Con `fuentes`, solo las de esas
    fuentes (las vigentes en la configuración: una fuente sacada no debe hacer parecer que el volumen cayó)."""
    ruta = DATOS / "articulos" / f"{dia.isoformat()}.jsonl"
    if not ruta.exists():
        return 0
    n = 0
    with open(ruta, encoding="utf-8") as f:
        for l in f:
            if not l.strip():
                continue
            try:
                a = json.loads(l)
            except ValueError:
                continue
            if a.get("canal") in CANALES_SIN_CONTROL or (fuentes is not None and a.get("fuente") not in fuentes):
                continue
            n += 1
    return n


def base_volumen(fecha, fuentes: set[str] | None = None) -> tuple[int, int | None, str]:
    """(publicaciones de ayer, volumen habitual, con qué se comparó).

    Lo habitual es la mediana de los 7 días anteriores o, si es menor, la del mismo día de la semana en las 3 semanas
    anteriores: el fin de semana se publica mucho menos y compararlo con días hábiles inflaba la alarma (pasó el 20 y
    21 de diciembre de 2026)."""
    dia = lambda d: fecha.fromordinal(fecha.toordinal() - d)
    ayer = _guardados(dia(1), fuentes)
    base = [n for n in (_guardados(dia(d), fuentes) for d in range(2, 9)) if n]
    if len(base) < 4:
        return ayer, None, ""
    semana = round(statistics.median(base))
    # Los días de antes de que la recolección estuviera completa (histórico con pocas fuentes) no sirven de referencia.
    mismos = [n for n in (_guardados(dia(1 + 7 * k), fuentes) for k in (1, 2, 3)) if n >= 0.25 * semana]
    if len(mismos) >= 2 and statistics.median(mismos) < semana:
        return ayer, round(statistics.median(mismos)), "el mismo día de las semanas anteriores"
    return ayer, semana, "los 7 días anteriores"


def _pascua(anio: int):
    """Domingo de Pascua (algoritmo anónimo gregoriano)."""
    import datetime as dt
    a, b, c = anio % 19, anio // 100, anio % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes, dia = divmod(h + l - 7 * m + 114, 31)
    return dt.date(anio, mes, dia + 1)


def feriados_chile(anio: int, extra=()) -> set:
    """Feriados nacionales de Chile del año, para el control de volumen (los medios publican mucho menos).

    Incluye los que se mueven por ley: San Pedro y San Pablo y el 12 de octubre (al lunes más cercano, ley 19.668),
    Iglesias Evangélicas (ley 20.299), el 17 o 20 de septiembre (ley 20.215) y los Pueblos Indígenas (solsticio:
    se toman el 20 y el 21 de junio, porque cambia según el año). Las elecciones y feriados especiales van en
    `controles.feriados_extra` de ajustes (fechas AAAA-MM-DD)."""
    import datetime as dt
    f = lambda m, d: dt.date(anio, m, d)
    dias = {f(1, 1), f(5, 1), f(5, 21), f(6, 20), f(6, 21), f(7, 16), f(8, 15), f(9, 18), f(9, 19), f(11, 1),
            f(12, 8), f(12, 25)}
    pascua = _pascua(anio)
    dias |= {pascua - dt.timedelta(days=2), pascua - dt.timedelta(days=1)}
    for m, d in ((6, 29), (10, 12)):  # martes a jueves: lunes anterior; viernes: lunes siguiente
        dia = f(m, d)
        corrimiento = {1: -1, 2: -2, 3: -3, 4: 3}.get(dia.weekday(), 0)
        dias.add(dia + dt.timedelta(days=corrimiento))
    evangelicas = f(10, 31)
    dias.add(evangelicas + dt.timedelta(days={1: -4, 2: 2}.get(evangelicas.weekday(), 0)))
    if f(9, 18).weekday() == 1:
        dias.add(f(9, 17))
    elif f(9, 18).weekday() == 2:
        dias.add(f(9, 20))
    for e in extra or ():
        try:
            dias.add(dt.date.fromisoformat(str(e)))
        except ValueError:
            log.warning("Feriado extra con fecha que no se entiende: %s", e)
    return {d for d in dias if d.year == anio}


def controles(datos: dict, uso: dict, n_candidatas: int, fecha) -> list[str]:
    """Lo mínimo que debe cumplir una corrida para reemplazar el tablero publicado."""
    cfg = ajustes().get("controles") or {}
    problemas = []
    min_ia = cfg.get("min_pct_ia", 80)
    if datos["agenda"]["por_ia"] < min_ia:
        problemas.append(f"solo {datos['agenda']['por_ia']:.0f} % de las publicaciones se clasificó con IA (mínimo {min_ia} %)")
    if n_candidatas and (uso.get("palabras") or 0) > 0.2 * n_candidatas:
        problemas.append(f"{uso['palabras']} de {n_candidatas} narrativas se revisaron sin IA")
    k = datos["kpis"]
    min_f = cfg.get("min_fraccion_fuentes", 0.5)
    if k["fuentes"] and k["fuentes_activas"] / k["fuentes"] < min_f:
        problemas.append(f"solo {k['fuentes_activas']} de {k['fuentes']} fuentes trajeron publicaciones")
    vigentes = {f["nombre"] for _, f in recolectar_medios.todas_las_fuentes()}
    ayer, habitual, contra = base_volumen(fecha, vigentes or None)
    # Un feriado se publica mucho menos (el 25-dic-2026 fue 47 % de lo habitual y bloqueó la corrida del 26): ese día
    # el mínimo es más bajo, pero sigue habiendo uno para que una caída real de la recolección no pase.
    dia_anterior = fecha.fromordinal(fecha.toordinal() - 1)
    feriado = dia_anterior in feriados_chile(dia_anterior.year, cfg.get("feriados_extra"))
    minimo = cfg.get("min_fraccion_volumen_feriado", 0.25) if feriado else cfg.get("min_fraccion_volumen", 0.5)
    if habitual and ayer < minimo * habitual:
        problemas.append(f"ayer{' (feriado)' if feriado else ''} se guardaron {ayer} publicaciones de medios, sitios "
                         f"y YouTube, menos del {minimo * 100:.0f} % de lo habitual ({habitual}, mediana de {contra})")
    return problemas


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sin-red", action="store_true")
    ap.add_argument("--lectura", action="store_true")
    ap.add_argument("--publicar-igual", action="store_true", help="publicar aunque falle un control (corrida manual)")
    a = ap.parse_args()
    res = correr(con_red=not a.sin_red, forzar_lectura=a.lectura, publicar_igual=a.publicar_igual)
    if res.get("controles"):
        raise SystemExit("No se publicó: " + "; ".join(res["controles"]))
