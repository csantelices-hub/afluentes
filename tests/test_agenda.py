from afluentes import agenda, metricas


def test_por_palabras():
    assert agenda.por_palabras("Sequía en Petorca: vecinos sin agua potable") == "medio_ambiente"
    assert agenda.por_palabras("Detienen a banda de narcotráfico en Antofagasta") == "seguridad"
    assert agenda.por_palabras("Colo Colo gana la Copa Chile") == "deporte_espectaculos"
    assert agenda.por_palabras("Un día cualquiera") == agenda.OTROS


def art(f, n, tema):
    return {"fuente": f, "nicho": n, "tema": tema, "titulo": "x", "enlace": f + tema, "fecha": "2026-12-10"}


def test_inclinacion(monkeypatch):
    original = agenda.ajustes
    monkeypatch.setattr(agenda, "ajustes", lambda: dict(original(), inclinacion_min_publicaciones=0))
    arts = [art("A", "derecha", "seguridad"), art("B", "derecha", "seguridad"), art("C", "derecha", "economia"),
            art("D", "izquierda", "medio_ambiente"), art("E", "izquierda", "seguridad"), art("F", "izquierda", "medio_ambiente")]
    r = {t["id"]: t for t in agenda.calcular(arts, [])["temas"]}
    assert r["seguridad"]["inclinacion"] > 0 and r["medio_ambiente"]["inclinacion"] == -1


def test_umbral_politico():
    cfg = {"min_fuentes_por_nicho": 2, "min_proporcion_nicho": 0.06, "proporcion_por_nicho": {"derecha": 0.15}}
    arts = [{"fuente": f"F{i}", "nicho": "derecha"} for i in range(30)] + [{"fuente": f"G{i}", "nicho": "hogar"} for i in range(30)]
    m = metricas.minimos_por_nicho(arts, cfg)
    assert m["derecha"] == 5 and m["hogar"] == 2


def test_actores():
    from afluentes import actores
    assert actores.en_titulo("Felipe Kast critica al presidente Kast por Los Bronces") == {"Felipe Kast", "José Antonio Kast", "Anglo American"}
    arts = [{"titulo": "FIMA presenta recurso contra Los Bronces", "fuente": "FIMA", "nicho": "ambientalismo"}]
    actores.marcar(arts)
    assert arts[0]["actores"] == ["Anglo American"]  # FIMA no se cuenta a sí misma


def test_lectura_minuta():
    from afluentes import lectura
    t = lambda tid, nombre, total, der, izq, incl: {"id": tid, "nombre": nombre, "peso_total": total, "peso_total_previo": total - 1,
        "peso": {"derecha": der, "izquierda": izq, "ambientalismo": 20 if tid == "medio_ambiente" else 1},
        "inclinacion": incl, "actores": {"total": [{"nombre": "SMA", "menciones": 3}]}, "ejemplos": {}}
    datos = {"agenda": {"temas": [t("seguridad", "Seguridad", 5, 7, 2, 0.55), t("medio_ambiente", "Medio ambiente", 2, 1, 5, -0.67)]},
             "actores": [{"nombre": "Gobierno", "menciones": 40, "cambio_pct": 10}], "narrativas": [], "avisos": [], "brechas": {}}
    r = lectura.plantilla(datos)
    titulos = [a["titulo"] for a in r["analisis"]]
    assert titulos[0] == "Los temas de la semana" and "El ángulo ambiental" in titulos and titulos[-1] == "Con cautela"
    assert r["temas"][0]["lado"] == "pesa más en la derecha"


def test_candidatas_tope_por_tema():
    from afluentes import narrativas
    ns = [{"tema": "otros", "articulos": []} for _ in range(5)] + [{"tema": "seguridad", "articulos": []} for _ in range(5)]
    c = narrativas.candidatas(ns, 6, {"otros": 2}, 3)
    assert [n["tema"] for n in c] == ["otros", "otros", "seguridad", "seguridad", "seguridad"]


def test_depurar_saca_fuera():
    from afluentes import marcos
    n = {"articulos": [{"enlace": str(i), "fuente": str(i), "titulo": "t"} for i in range(5)], "articulos_previos": []}
    marcos.depurar(n, {"1", "3"}, {str(i) for i in range(5)})
    assert [a["enlace"] for a in n["articulos"]] == ["0", "2", "4"]


def test_pico_serie():
    from afluentes.tendencias import pico_serie
    # El pico se mide en veces la referencia: 9 frente a 20 = 0,45 «horóscopos»
    serie = [("d", 1)] * 60 + [("d", 0)] * 3 + [("d", 9), ("d", 4), ("d", 2), ("d", 1)]
    r = pico_serie(serie, ancla=[("d", 20)] * 67)
    assert r["indice"] == 0.45 and r["anterior"] is None  # la semana anterior tenía pocas búsquedas
    assert r["nuevo"] is False and r["alza"] == 9.0         # ya se buscaba: su alza sobre lo habitual
    assert pico_serie([("d", 0)] * 70)["indice"] is None
    # Pocas búsquedas frente a la referencia: no se calcula
    ruido = [("d", 0)] * 63 + [("d", 5), ("d", 0), ("d", 0), ("d", 0)]
    assert pico_serie(ruido, ancla=[("d", 100)] * 67)["indice"] is None
    # Hecho nuevo, sin búsquedas antes: ya no da siempre el máximo; se compara con la referencia y se marca nuevo
    nuevo = [("d", 0)] * 63 + [("d", 50), ("d", 30), ("d", 10), ("d", 5)]
    r = pico_serie(nuevo, ancla=[("d", 100)] * 67)
    assert r["indice"] == 0.5 and r["nuevo"] is True and r["alza"] is None
    grande = [("d", 0)] * 63 + [("d", 100), ("d", 60), ("d", 20), ("d", 5)]
    assert pico_serie(grande, ancla=[("d", 7)] * 67)["indice"] == 14.3   # dos hechos nuevos se pueden ordenar
    # Sin referencia (datos antiguos): no se calcula, porque no hay escala común
    assert pico_serie(serie)["indice"] is None


def test_cifras_sin_respaldo():
    from afluentes import lectura
    datos = {"agenda": [{"tema": "Salud", "peso": 12.4, "inclinacion": 0.35}]}
    lec = {"puntos": ["Salud pesa 12,4 % de la agenda", "La derecha llega a 35 %"], "analisis": [{"titulo": "x", "texto": "Sube a 47 %"}]}
    assert lectura.cifras_sin_respaldo(lec, datos) == ["47 %"]


def test_atribuciones_erradas():
    from afluentes import lectura
    datos = {"temas_de_agenda": [{"tema": "Salud", "pct_en_derecha": 8.5, "pct_en_izquierda": 4.0}],
             "actores_semana": [{"nombre": "Anglo American", "menciones": 171, "lados": {"izquierda": 27, "derecha": 4}}]}
    lec = {"puntos": ["Salud pesa 8,5 % en la derecha y 4 % en la izquierda.",
                      "Anglo American suma 27 menciones en derecha."], "analisis": []}
    malas = lectura.atribuciones_erradas(lec, datos)
    assert len(malas) == 1 and malas[0].startswith("27 menciones en derecha")


def test_inclinacion_con_pocos_datos_no_se_calcula():
    arts = [art("A", "derecha", "seguridad"), art("E", "izquierda", "seguridad")]
    r = {t["id"]: t for t in agenda.calcular(arts, [])["temas"]}
    assert r["seguridad"]["inclinacion"] is None


def test_prefijo_de_seccion_no_es_ruido():
    from afluentes.comun import es_ruido
    base = {"fuente": "Medio", "canal": "google", "dominio": "medio.cl"}
    assert es_ruido(base | {"titulo": "VIDEO | Vecinos de Arica denuncian cortes de agua por tercer día seguido"}) is None
    assert es_ruido(base | {"titulo": "Vancouver - Revista de Arquitectura - Universidad de Chile"}) == "no es noticia"


def test_unir_repetidas(monkeypatch):
    from afluentes import marcos
    monkeypatch.setattr(marcos, "_cliente", lambda: None)
    a = lambda f, t: {"fuente": f, "titulo": t, "enlace": f + t}
    n1 = {"nombre": "Renuncia de Tomás Rau", "busqueda": "Tomás Rau", "articulos": [a("x", "1"), a("y", "2"), a("z", "3")]}
    n2 = {"nombre": "Renuncia de Tomás Rau", "busqueda": "Tomas Rau", "articulos": [a("x", "1"), a("w", "4")]}
    n3 = {"nombre": "Copa Chile", "busqueda": "Copa Chile", "articulos": [a("q", "5")]}
    salida = marcos.unir_repetidas([n1, n2, n3])
    assert len(salida) == 2
    rau = next(s for s in salida if s["busqueda"].startswith("Tom"))
    assert len(rau["articulos"]) == 4  # sin repetir la publicación que estaba en los dos


def test_parecidas_se_senalan_a_la_ia(monkeypatch):
    from afluentes import marcos
    a = lambda f, t: {"fuente": f, "titulo": t, "enlace": f + t}
    n1 = {"nombre": "Cuarto cambio de gabinete de Kast", "busqueda": "cambio gabinete", "articulos": [a("x", "1")]}
    n2 = {"nombre": "Renuncia de Tomás Rau al Ministerio del Trabajo", "busqueda": "Tomás Rau", "articulos": [a("y", "2")]}
    n3 = {"nombre": "Cambio de gabinete de Kast con Ramírez", "busqueda": "Guillermo Ramírez", "articulos": [a("z", "3")]}
    n4 = {"nombre": "Banco Central sube la tasa de interés", "busqueda": "TPM", "articulos": [a("w", "4")]}
    assert marcos.parecidas([n1, n2, n3, n4]) == [(0, 2)]
    pedidos = []
    monkeypatch.setattr(marcos, "_cliente", lambda: object())
    monkeypatch.setattr(marcos, "preguntar_claude", lambda t, prompt, *x: pedidos.append(prompt) or "[[0, 2]]")
    salida = marcos.unir_repetidas([n1, n2, n3, n4])
    assert "[0, 2]" in pedidos[0] and "Guillermo Ramírez" in pedidos[0]
    assert len(salida) == 3 and len(salida[0]["articulos"]) == 2


def test_cruce_y_cuadrante(monkeypatch):
    from afluentes import metricas
    monkeypatch.setattr(metricas, "_MEDIOS", {"Radio X", "Diario Y"})
    monkeypatch.setattr(metricas, "nichos", lambda: {"farandula": {"grupo": "masivo"}, "futbol": {"grupo": "masivo"},
                                                     "regiones": {"grupo": "identitario"}, "salud": {"grupo": "vida_cotidiana"},
                                                     "hogar": {"grupo": "vida_cotidiana"}})
    cfg = {"trasciende": {"min_nichos": 5, "min_grupos": 3, "min_nichos_con_voces": 2, "min_busquedas": 1}}
    reached = ["farandula", "futbol", "hogar", "regiones", "salud"]
    solo_medios = [{"fuente": "Radio X", "nicho": n} for n in reached]
    cr = metricas.cruce(solo_medios, reached)
    assert cr["grupos"] == ["identitario", "masivo", "vida_cotidiana"] and cr["nichos_con_voces"] == []
    assert metricas.cuadrante(5, 2.0, cfg, cr) == "busca"          # 5 nichos, pero solo medios: no cruza
    voces = solo_medios + [{"fuente": "Colegio A", "nicho": "salud"}, {"fuente": "Fundación B", "nicho": "hogar"}]
    assert metricas.cuadrante(5, 2.0, cfg, metricas.cruce(voces, reached)) == "trascendio"
