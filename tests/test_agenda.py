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
    # Solo la cuenta: sin los mínimos de publicaciones y fuentes (esos se prueban abajo)
    monkeypatch.setattr(agenda, "ajustes", lambda: dict(original(), inclinacion_min_publicaciones=0,
                                                          inclinacion_min_fuentes_lado=0, inclinacion_max_parte_fuente=1))
    arts = [art("A", "derecha", "seguridad"), art("B", "derecha", "seguridad"), art("C", "derecha", "economia"),
            art("D", "izquierda", "medio_ambiente"), art("E", "izquierda", "seguridad"), art("F", "izquierda", "medio_ambiente")]
    r = {t["id"]: t for t in agenda.calcular(arts, [])["temas"]}
    assert r["seguridad"]["inclinacion"] > 0 and r["medio_ambiente"]["inclinacion"] == -1


def test_inclinacion_no_se_muestra_si_depende_de_una_fuente():
    from collections import Counter
    def muchos(fuente, lado, n):
        return [dict(art(fuente, lado, "seguridad"), enlace=f"{fuente}{i}") for i in range(n)]
    parejo = muchos("A", "derecha", 5) + muchos("B", "derecha", 5) + muchos("C", "derecha", 5) + muchos("D", "derecha", 5) \
        + muchos("E", "izquierda", 4) + muchos("F", "izquierda", 4) + muchos("G", "izquierda", 4) + muchos("H", "izquierda", 4)
    bruto = Counter((a["nicho"], a["tema"]) for a in parejo)
    assert agenda._inclinacion_no_valida(parejo, "seguridad", bruto) == ""
    radio = parejo + muchos("Radio Agricultura", "derecha", 40)
    bruto = Counter((a["nicho"], a["tema"]) for a in radio)
    assert agenda._inclinacion_no_valida(radio, "seguridad", bruto).startswith("Radio Agricultura es el 67 %")
    dos = muchos("A", "derecha", 10) + muchos("B", "derecha", 10) + muchos("E", "izquierda", 4) * 1 \
        + muchos("F", "izquierda", 4) + muchos("G", "izquierda", 4)
    bruto = Counter((a["nicho"], a["tema"]) for a in dos)
    assert agenda._inclinacion_no_valida(dos, "seguridad", bruto) == "menos de 3 fuentes en derecha"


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


def test_union_por_contenido(monkeypatch):
    from afluentes import marcos
    a = lambda f, t: {"fuente": f, "titulo": t, "enlace": f + t}
    gab = ["Kast anuncia cuarto cambio de gabinete con nuevos ministros", "Juran Schalper y Ramírez en el cambio de gabinete",
           "Cambio de gabinete: Schalper asume Trabajo y Ramírez Energía"]
    n1 = {"nombre": "Cuarto cambio de gabinete de Kast", "busqueda": "cambio gabinete", "articulos": [a("x", t) for t in gab]}
    n2 = {"nombre": "Banco Central sube la tasa", "busqueda": "TPM",
          "articulos": [a("y", "Banco Central sube la tasa de política monetaria"), a("z", "Consejo del Banco Central eleva la TPM")]}
    n3 = {"nombre": "Cambio de gabinete con Ramírez", "busqueda": "Guillermo Ramírez",
          "articulos": [a("w", "Guillermo Ramírez jura como ministro de Energía en el cambio de gabinete"),
                        a("v", "Schalper y Ramírez, los nuevos ministros del cambio de gabinete")]}
    n4 = {"nombre": "Copa Chile", "busqueda": "Copa Chile", "articulos": [a("q", "Colo Colo gana la final de Copa Chile")]}
    pedidos = []
    monkeypatch.setattr(marcos, "_cliente", lambda: object())
    # la IA «quiere» unir todo: igual no puede unir pares con contenido distinto
    monkeypatch.setattr(marcos, "preguntar_claude", lambda t, prompt, *x: pedidos.append(prompt) or "[0, 1, 2, 3, 4, 5]")
    S = marcos.similitud_contenido([n1, n2, n3, n4])
    assert S[0, 2] >= 0.25 and S[0, 1] < 0.15 and S[1, 3] < 0.15
    salida = marcos.unir_repetidas([n1, n2, n3, n4])
    assert len(salida) == 3
    assert any(len(s["articulos"]) == 5 for s in salida)  # gabinete unido, sin pasar por la IA
    assert not pedidos  # no había pares dudosos

def test_ia_no_une_por_encadenamiento(monkeypatch):
    import numpy as np
    from afluentes import marcos
    ns = [{"nombre": "Renuncia de Rau"}, {"nombre": "Nuevo ministro Schalper"}, {"nombre": "Schalper y las 40 horas"}]
    S = np.array([[1, 0.21, 0.17], [0.21, 1, 0.23], [0.17, 0.23, 1]])
    monkeypatch.setattr(marcos, "similitud_contenido", lambda x: S)
    monkeypatch.setattr(marcos, "_cliente", lambda: object())
    monkeypatch.setattr(marcos, "_juntar", lambda g: {"nombre": " + ".join(x["nombre"] for x in g)})
    monkeypatch.setattr(marcos, "_muestra", lambda x: [])
    pedidos = []
    # pares: 0 = Rau/Schalper, 1 = Rau/40 horas, 2 = Schalper/40 horas; la IA separa Rau de las 40 horas
    monkeypatch.setattr(marcos, "preguntar_claude", lambda t, prompt, *x: pedidos.append(prompt) or "[0, 2]")
    salida = sorted(x["nombre"] for x in marcos.unir_repetidas(ns))
    assert len(pedidos) == 1 and len(salida) == 2
    assert "Renuncia de Rau" in salida  # Schalper se une con las 40 horas (el par más parecido), no con Rau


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


def test_reagrupar_rescata_noticias_chicas():
    from afluentes import narrativas
    a = lambda f, t, tema: {"fuente": f, "titulo": t, "enlace": f + t, "tema": tema, "canal": "google", "fecha": "2026-12-24"}
    aves = [a(f"M{i}", f"Mortandad de aves en la laguna del parque {x} preocupa a vecinos", "medio_ambiente")
            for i, x in enumerate(["Mapocho", "Mapocho norte", "Mapocho sur", "de Quilicura"])]
    otros = [a(f"O{i}", t, "medio_ambiente") for i, t in enumerate(
        ["Anglo American anuncia plan de remediación", "Ministro visita Los Bronces", "Protesta en Las Condes por el agua",
         "Vecinos de Lo Barnechea denuncian olores", "Codelco revisa relaves en Andina"])]
    ns = narrativas.reagrupar(aves + otros + aves[:2], [])
    assert any(len({x["fuente"] for x in n["articulos"]}) >= 3 and "aves" in n["central"].lower() for n in ns)
    assert all(n["id"].startswith("medi-") and n["tema"] == "medio_ambiente" for n in ns)


def test_al_llenar_no_se_juntan_las_que_ya_estaban(monkeypatch):
    import numpy as np
    from afluentes import marcos
    ns = [{"nombre": "Mapocho"}, {"nombre": "Querella contra Anglo"}, {"nombre": "Derrames de Los Bronces"}]
    S = np.array([[1, 0.10, 0.6], [0.10, 1, 0.7], [0.6, 0.7, 1]])  # las dos casi idénticas a la nueva
    monkeypatch.setattr(marcos, "similitud_contenido", lambda x: S)
    monkeypatch.setattr(marcos, "_juntar", lambda g: {"nombre": " + ".join(x["nombre"] for x in g)})
    monkeypatch.setattr(marcos, "_cliente", lambda: None)
    salida = marcos.unir_repetidas(ns, distintas=2)
    assert len(salida) == 2  # la nueva se une a una sola; Mapocho y la querella siguen separadas
    assert sum("Mapocho" in x["nombre"] for x in salida) == 1 and sum("Querella" in x["nombre"] for x in salida) == 1


def _equipo(no_unir=(), unir=()):
    return lambda: {"criterios": [], "ejemplos": [], "no_unir": [dict(a=a, b=b) for a, b in no_unir],
                    "unir": [dict(a=a, b=b) for a, b in unir]}


def test_nombres_del_equipo_se_reconocen_aunque_cambien():
    from afluentes import marcos
    assert marcos.coincide("Renuncia de Muga a directorio de ENAP", "Renuncia de Cristián Muga en ENAP")
    assert marcos.coincide("Declaración como imputado de CEO de Anglo American", "Imputación del CEO de Anglo American")
    assert not marcos.coincide("Querella del CDE contra ejecutivos de Anglo American", "Imputación del CEO de Anglo American")
    assert not marcos.coincide("Cámara pide renuncia de ministra Toledo", "Renuncia de Cristián Muga en ENAP")


def test_equipo_separa_aunque_se_parezcan_y_sin_encadenar(monkeypatch):
    import numpy as np
    from afluentes import marcos
    ns = [{"nombre": "Bono de hasta $100 mil por hijo"}, {"nombre": "Reajuste del sector público aprobado"},
          {"nombre": "Congreso despacha leyes antes del receso"}]
    # muy parecidas todas: sin la decisión del equipo se unirían las tres por contenido
    S = np.array([[1, 0.5, 0.5], [0.5, 1, 0.5], [0.5, 0.5, 1]])
    monkeypatch.setattr(marcos, "similitud_contenido", lambda x: S)
    monkeypatch.setattr(marcos, "_juntar", lambda g: {"nombre": " + ".join(x["nombre"] for x in g)})
    monkeypatch.setattr(marcos, "_cliente", lambda: None)
    monkeypatch.setattr(marcos, "correcciones", _equipo(no_unir=[("Reajuste del sector público aprobado por el Congreso",
                                                                    "Bono de hasta $100 mil por hijo")]))
    reg = []
    salida = [x["nombre"] for x in marcos.unir_repetidas(ns, reg)]
    assert len(salida) == 2 and not any("Bono" in x and "Reajuste" in x for x in salida)
    assert reg[0]["por"] == "el equipo las separó"


def test_equipo_une_efectos_directos(monkeypatch):
    import numpy as np
    from afluentes import marcos
    ns = [{"nombre": "Derrame minero en el río Mapocho"}, {"nombre": "Muerte de aves y peces en Los Leones"}]
    monkeypatch.setattr(marcos, "similitud_contenido", lambda x: np.array([[1, 0.05], [0.05, 1]]))
    monkeypatch.setattr(marcos, "_juntar", lambda g: {"nombre": " + ".join(x["nombre"] for x in g)})
    monkeypatch.setattr(marcos, "_cliente", lambda: None)
    monkeypatch.setattr(marcos, "correcciones", _equipo(unir=[("Derrame minero en el río Mapocho",
                                                                 "Muerte de aves y peces en Los Leones")]))
    assert len(marcos.unir_repetidas(ns)) == 1


def test_misma_busqueda_la_decide_la_ia(monkeypatch):
    import numpy as np
    from afluentes import marcos
    ns = [{"nombre": "Derrame minero en el río Mapocho", "busqueda": "Mapocho"},
          {"nombre": "Clausura de Los Bronces", "busqueda": "Mapocho"}]
    monkeypatch.setattr(marcos, "similitud_contenido", lambda x: np.array([[1, 0.05], [0.05, 1]]))
    monkeypatch.setattr(marcos, "_juntar", lambda g: {"nombre": " + ".join(x["nombre"] for x in g)})
    monkeypatch.setattr(marcos, "_muestra", lambda x: [])
    monkeypatch.setattr(marcos, "_cliente", lambda: object())
    monkeypatch.setattr(marcos, "correcciones", _equipo(no_unir=[("Bono por hijo", "Reajuste sector público")]))
    pedidos = []
    monkeypatch.setattr(marcos, "preguntar_claude", lambda t, prompt, *x: pedidos.append(prompt) or "[]")
    reg = []
    assert len(marcos.unir_repetidas(ns, reg)) == 2  # antes la misma búsqueda las unía sola
    assert len(pedidos) == 1 and "Bono por hijo" in pedidos[0]  # la IA ve los casos del equipo
    assert reg[-1]["por"] == "la IA las separó"


def test_casos_agrupan_y_ordenan(monkeypatch, tmp_path):
    from afluentes import marcos, metricas
    (tmp_path / "estado").mkdir()
    monkeypatch.setattr(marcos, "DATOS", tmp_path)
    ns = [{"nombre": "Derrame en el Mapocho", "id": "a"}, {"nombre": "Bono por hijo", "id": "b"},
          {"nombre": "Clausura de Los Bronces", "id": "c"}]
    monkeypatch.setattr(marcos, "preguntar_claude", lambda *x: '{"0": "Crisis del Mapocho", "2": "Crisis del Mapocho", "1": "Solo"}')
    casos = marcos.asignar_casos(ns, object())
    assert casos == {"Crisis del Mapocho": ["Derrame en el Mapocho", "Clausura de Los Bronces"]}
    assert ns[1]["caso"] == ""  # un caso con una sola narrativa no agrupa
    filas = [{"id": "a", "caso": "Crisis del Mapocho", "tema": "medio_ambiente", "intensidad": 200},
             {"id": "b", "caso": "", "tema": "medio_ambiente", "intensidad": 100},
             {"id": "c", "caso": "Crisis del Mapocho", "tema": "energia_mineria", "intensidad": 40},
             {"id": "d", "caso": "Crisis del Mapocho", "tema": "gobierno_politica", "intensidad": 30},
             {"id": "e", "caso": "", "tema": "economia", "intensidad": 80}]
    metricas.ordenar(filas, {"temas_arriba": ["medio_ambiente", "energia_mineria"]})
    assert [f["id"] for f in filas] == ["a", "c", "b", "e", "d"]  # el caso va junto dentro de su bloque


def test_unir_del_equipo_no_fuerza_nombres_a_medias(monkeypatch):
    import numpy as np
    from afluentes import marcos
    ns = [{"nombre": "Derrame minero en el río Mapocho"}, {"nombre": "Clausura de Los Bronces por derrame en el río Mapocho"}]
    monkeypatch.setattr(marcos, "similitud_contenido", lambda x: np.array([[1, 0.05], [0.05, 1]]))
    monkeypatch.setattr(marcos, "_juntar", lambda g: {"nombre": " + ".join(x["nombre"] for x in g)})
    monkeypatch.setattr(marcos, "_muestra", lambda x: [])
    monkeypatch.setattr(marcos, "_cliente", lambda: object())
    monkeypatch.setattr(marcos, "correcciones", _equipo(unir=[("Derrame minero en el río Mapocho", "Muerte de peces por derrame en el río Mapocho")]))
    pedidos = []
    monkeypatch.setattr(marcos, "preguntar_claude", lambda t, prompt, *x: pedidos.append(prompt) or "[]")
    assert len(marcos.unir_repetidas(ns)) == 2 and len(pedidos) == 1  # no se unen a la fuerza: decide la IA


def test_si_la_ia_no_responde_la_lista_no_separa_todo(monkeypatch):
    import numpy as np
    from afluentes import marcos
    ns = [{"nombre": "Derrames de Los Bronces en el Mapocho", "busqueda": "Mapocho"},
          {"nombre": "Derrame minero de Los Bronces en el Mapocho", "busqueda": "Mapocho"}]
    monkeypatch.setattr(marcos, "similitud_contenido", lambda x: np.array([[1, 0.05], [0.05, 1]]))
    monkeypatch.setattr(marcos, "_juntar", lambda g: {"nombre": " + ".join(x["nombre"] for x in g)})
    monkeypatch.setattr(marcos, "_muestra", lambda x: [])
    monkeypatch.setattr(marcos, "_cliente", lambda: object())
    monkeypatch.setattr(marcos, "correcciones", _equipo())
    pedidos = []
    monkeypatch.setattr(marcos, "preguntar_claude", lambda t, prompt, *x: pedidos.append(prompt) or "Analicemos cada par…")
    reg = []
    assert len(marcos.unir_repetidas(ns, reg)) == 1 and len(pedidos) == 2  # reintenta y vuelve a la regla anterior
    assert reg[-1]["por"] == "misma búsqueda (sin IA)"


def test_minuta_cuenta_bien_los_nichos():
    from afluentes import lectura
    narr = [{"nombre": "Derrame minero en el río Mapocho", "n_nichos": 6}, {"nombre": "Bono de hasta $100 mil por hijo", "n_nichos": 6},
            {"nombre": "Renuncia de Cristián Muga en ENAP", "n_nichos": 5}]
    ia = {"narrativas": narr, "narrativas_con_mas_nichos": lectura._mas_nichos(narr)}
    mal = {"puntos": ["Las narrativas con más nichos son el derrame en el Mapocho (seis nichos) y la renuncia de Cristián "
                      "Muga en ENAP (cinco nichos)."], "analisis": []}
    assert lectura.nichos_mal_contados(mal, ia) == ["dice cuáles llegan a más nichos pero omite «Bono de hasta $100 mil por hijo»"]
    ok = {"puntos": ["Llegan a más nichos el derrame minero en el Mapocho y el bono de hasta $100 mil por hijo (6 nichos)."],
          "analisis": [{"texto": "La renuncia de Muga en ENAP llega a cinco nichos."}]}
    assert lectura.nichos_mal_contados(ok, ia) == []
    assert lectura.nichos_mal_contados({"puntos": ["La renuncia de Muga en ENAP llegó a seis nichos."], "analisis": []}, ia)


def test_fallas_de_la_ia_se_avisan_en_el_tablero():
    from afluentes import construir_sitio
    av = construir_sitio.avisos({}, {}, {"fallidas": 2, "uniones_sin_ia": 1}, 1000, 500, None)
    textos = " ".join(a["texto"] for a in av)
    assert "falló dos veces al revisar 2 narrativas" in textos and "no respondió al decidir qué narrativas unir" in textos


def _grupo(n_fuentes, tema="otros"):
    return {"id": "x", "tema": tema, "articulos": [{"fuente": f"F{i}", "titulo": f"Titular {i}", "enlace": f"e{i}"}
                                                    for i in range(n_fuentes)]}


def _responde(monkeypatch, marcos, **datos):
    import json
    monkeypatch.setattr(marcos, "_muestra", lambda n: n["articulos"][:40])
    monkeypatch.setattr(marcos, "_etiquetas", lambda: ({}, {}))
    monkeypatch.setattr(marcos, "marcos", lambda: [{"id": "conflicto", "definicion": "x"}])
    monkeypatch.setattr(marcos, "preguntar_claude", lambda *x, **k: json.dumps({"marco": "conflicto", **datos}))


def test_efemeride_con_muchas_fuentes_queda_y_saludo_no(monkeypatch):
    from afluentes import marcos
    monkeypatch.setattr(marcos, "correcciones", _equipo())
    _responde(monkeypatch, marcos, coherente=True, nombre="Viejito Pascuero llega a Valparaíso", ruido="efemeride")
    assert marcos._con_claude(None, "m", _grupo(25))["coherente"] is True
    assert marcos._con_claude(None, "m", _grupo(12))["coherente"] is False
    _responde(monkeypatch, marcos, coherente=True, nombre="Saludos navideños de medios", ruido="saludo")
    assert marcos._con_claude(None, "m", _grupo(51))["coherente"] is False


def test_decision_del_equipo_manda(monkeypatch):
    from afluentes import marcos
    monkeypatch.setattr(marcos, "correcciones", lambda: {"criterios": [], "no_unir": [], "unir": [], "ejemplos": [
        {"narrativa": "Centenario de la coronación de la Virgen del Carmen", "decision": "queda"},
        {"narrativa": "Matrimonio civil de Gabriel Boric", "decision": "fuera"}]})
    _responde(monkeypatch, marcos, coherente=True, nombre="Centenario de la coronación de la Virgen del Carmen", ruido="efemeride")
    r = marcos._con_claude(None, "m", _grupo(10))
    assert r["coherente"] is True and r["_motivo"].startswith("decisión del equipo: queda")
    _responde(monkeypatch, marcos, coherente=True, nombre="Matrimonio civil de Gabriel Boric en Punta Arenas", ruido="no")
    assert marcos._con_claude(None, "m", _grupo(24))["coherente"] is False


def test_mayoria_mas_baja_en_medio_ambiente():
    from afluentes.marcos import decidir
    assert decidir(False, set(range(19)), 40, "Pronóstico de lluvias", "medio_ambiente")[0] is True   # 52 %
    assert decidir(False, set(range(19)), 40, "Bono por hijo", "economia")[0] is False               # 52 % < 60 %


def test_ruido_con_todo_marcado_como_ajeno_se_decide_por_el_ruido(monkeypatch):
    from afluentes import marcos
    monkeypatch.setattr(marcos, "correcciones", _equipo())
    todos = list(range(40))
    _responde(monkeypatch, marcos, coherente=False, fuera=todos, nombre="Viejito Pascuero llega a Valparaíso", ruido="efemeride")
    assert marcos._con_claude(None, "m", _grupo(25))["coherente"] is True       # 20+ fuentes: queda
    _responde(monkeypatch, marcos, coherente=False, fuera=todos, nombre="Saludos navideños de medios", ruido="saludo")
    r = marcos._con_claude(None, "m", _grupo(51))
    assert r["coherente"] is False and r["_motivo"].startswith("criterio del equipo: saludos")
    _responde(monkeypatch, marcos, coherente=False, fuera=todos, nombre="Titulares distintos", ruido="no")
    assert marcos._con_claude(None, "m", _grupo(30))["_motivo"].startswith("mezcla")  # sin ruido sigue siendo mezcla


def test_la_ia_clasifica_la_relacion_y_el_codigo_decide(monkeypatch):
    import numpy as np
    from afluentes import marcos
    ns = [{"nombre": "Derrame minero en el río Mapocho"}, {"nombre": "Muerte de aves en Los Leones"},
          {"nombre": "Querella contra Anglo American"}]
    S = np.array([[1, 0.2, 0.2], [0.2, 1, 0.05], [0.2, 0.05, 1]])
    monkeypatch.setattr(marcos, "similitud_contenido", lambda x: S)
    monkeypatch.setattr(marcos, "_juntar", lambda g: {"nombre": " + ".join(x["nombre"] for x in g)})
    monkeypatch.setattr(marcos, "_muestra", lambda x: [])
    monkeypatch.setattr(marcos, "_cliente", lambda: object())
    monkeypatch.setattr(marcos, "correcciones", _equipo())
    # pares: 0 = derrame/aves, 1 = derrame/querella
    monkeypatch.setattr(marcos, "preguntar_claude", lambda *x: '{"0": "efecto", "1": "decision"}')
    reg = []
    salida = sorted(x["nombre"] for x in marcos.unir_repetidas(ns, reg))
    assert salida == ["Derrame minero en el río Mapocho + Muerte de aves en Los Leones", "Querella contra Anglo American"] or \
           salida == ["Muerte de aves en Los Leones + Derrame minero en el río Mapocho", "Querella contra Anglo American"]
    rel = {(u["a"], u["b"]): (u["por"], u.get("relacion")) for u in reg}
    assert rel[("Derrame minero en el río Mapocho", "Querella contra Anglo American")] == ("la IA las separó", "decision")


def test_segunda_mirada_si_la_ia_se_contradice(monkeypatch):
    import json
    from afluentes import marcos
    monkeypatch.setattr(marcos, "correcciones", _equipo())
    monkeypatch.setattr(marcos, "_muestra", lambda n: n["articulos"][:40])
    monkeypatch.setattr(marcos, "_etiquetas", lambda: ({}, {}))
    monkeypatch.setattr(marcos, "marcos", lambda: [{"id": "conflicto", "definicion": "x"}])
    base = {"marco": "conflicto", "nombre": "Renuncia de Muga en ENAP", "resumen": "Kast pide la renuncia", "ruido": "no"}

    def respuestas(*seq):
        it = iter(seq)
        return lambda *x, **k: next(it)
    # todo marcado como ajeno: la segunda mirada dice que 30 de 30 tratan de lo mismo → queda
    monkeypatch.setattr(marcos, "preguntar_claude", respuestas(json.dumps(base | {"coherente": False, "fuera": list(range(30))}),
                                                                json.dumps({"dentro": list(range(30))})))
    assert marcos._con_claude(None, "m", _grupo(30))["coherente"] is True
    # nada marcado: la segunda mirada dice que solo 5 de 30 → mezcla
    monkeypatch.setattr(marcos, "preguntar_claude", respuestas(json.dumps(base | {"coherente": False, "fuera": []}),
                                                                json.dumps({"dentro": [0, 1, 2, 3, 4]})))
    assert marcos._con_claude(None, "m", _grupo(30))["coherente"] is False



def test_minuta_no_confunde_total_de_nichos_ni_nombres_parecidos():
    from afluentes import lectura
    narr = [{"nombre": "Contaminación del río Mapocho y agua potable", "n_nichos": 8},
            {"nombre": "Crisis ambiental del río Mapocho", "n_nichos": 5}]
    ia = {"narrativas": narr, "narrativas_con_mas_nichos": lectura._mas_nichos(narr)}
    texto = {"puntos": ["La contaminación del río Mapocho y el agua potable llega a 8 de 16 nichos.",
                        "Lo del río Mapocho se repite en 8 nichos."], "analisis": []}
    assert lectura.nichos_mal_contados(texto, ia) == []



def test_grupos_gigantes_se_separan_por_hecho(monkeypatch):
    from afluentes import narrativas
    monkeypatch.setattr(narrativas, "ajustes", lambda: {"dividir_grupos_desde": 6, "umbral_agrupacion": 0.7,
                                                         "umbral_fusion": 0.75, "max_df_tema": 0.6})
    a = lambda i, t: {"fuente": f"F{i}", "titulo": t, "enlace": f"{i}{t}", "tema": "medio_ambiente", "fecha": "2026-12-28",
                      "canal": "google", "nicho": "medios"}
    querella = [a(i, f"Gobierno presenta querella contra Anglo American por Ley de Seguridad del Estado {i}") for i in range(5)]
    imputado = [a(i + 10, f"CEO de Anglo American declara como imputado ante la Fiscalía Oriente {i}") for i in range(5)]
    grande = {"id": "g", "central": "Anglo American", "tema": "medio_ambiente", "articulos": querella + imputado}
    chica = {"id": "c", "central": "otra", "tema": "economia", "articulos": [a(i + 30, "Bono por hijo") for i in range(3)]}
    reg = []
    salida = narrativas.dividir_grandes([grande, chica], [], registro=reg)
    assert len(salida) == 3 and reg[0]["subgrupos"] == 2
    assert all(x.get("de_grupo_grande") == "g" for x in salida if x["id"] != "c")


def test_nombre_corregido_por_el_equipo(monkeypatch):
    from afluentes import marcos
    monkeypatch.setattr(marcos, "correcciones", lambda: {"criterios": [], "no_unir": [], "unir": [], "ejemplos": [
        {"narrativa": "Reajuste del sector público aprobado por el Congreso",
         "decision": "nombre:Reajuste de sueldos y aguinaldos del sector público"}]})
    _responde(monkeypatch, marcos, coherente=True, nombre="Reajuste del sector público aprobado por el Congreso", ruido="no")
    assert marcos._con_claude(None, "m", _grupo(15))["nombre"] == "Reajuste de sueldos y aguinaldos del sector público"
