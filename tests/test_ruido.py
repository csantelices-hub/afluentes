from afluentes.comun import es_ruido


def r(titulo, fuente="Medio", canal="google"):
    return es_ruido({"titulo": titulo, "fuente": fuente, "dominio": "", "canal": canal})


def test_productos_y_menus_son_ruido():
    assert r("BL3Z8501A BBA AGUA 4 PERNOS F150 2012/3.5/B/", "Easy")
    assert r("Set de 6 Frascos Herméticos Vidrio Tapa Bambú de 600ml", "Sodimac")
    assert r("Cerrar - La Estrella de Arica", "La Estrella de Arica")
    assert r("- Servicio de Salud del Maule", "Servicio de Salud Maule")
    assert r("Visa Days | Navidad", "Banco de Chile")
    assert r("BITS29.pdf", "Universidad de Chile")


def test_titulares_reales_no_son_ruido():
    assert r("No va más: Presidente Kast removió al ministro Iván Poduje - BioBioChile", "Radio Bío-Bío") is None
    assert r("Lluvia en la Región Metropolitana: Jaime Leyton adelantó hasta 25 mm de agua") is None
    assert r("CPC 2026 - Impulsando la empleabilidad en todo Chile - Inacap", "Inacap") is None
    assert r("Bupa exige al Estado más de US$700 millones ante el CIADI por pérdidas") is None


def test_instagram_no_se_filtra():
    assert r("¿Regresa el Peluca? 😱", canal="instagram") is None


def test_avisos_de_empleo_son_ruido():
    from afluentes.comun import es_ruido
    for t in ("Se busca médico/a cirujano/a para atención de urgencia en Los Ángeles",
              "Hospital Santiago Oriente invita a su proceso de selección para dos cargos"):
        assert es_ruido({"titulo": t, "canal": "sitio", "fuente": "Colegio Médico"})
    assert not es_ruido({"titulo": "Se necesita saber la verdad sobre lo que pasó", "canal": "google", "fuente": "El Líbero"})
    assert not es_ruido({"titulo": "COLMED y FONASA acuerdan mesa de trabajo para revisar aranceles",
                         "canal": "sitio", "fuente": "Colegio Médico"})


def test_avisos_legales_son_ruido():
    from afluentes.comun import es_ruido
    assert es_ruido({"titulo": "Orden de no pago: Banco BCI 21/12/2026", "canal": "rss", "fuente": "El Líbero"})
    assert es_ruido({"titulo": "EMPRESA DE AGUA POTABLE S.A. «FE DE ERRATAS»", "canal": "rss", "fuente": "El Líbero"})
    assert es_ruido({"titulo": "Junta de accionistas de una sociedad cualquiera del sur", "canal": "rss", "fuente": "El Líbero",
                     "enlace": "https://ellibero.cl/aviso-legal/junta-de-accionistas/"})
    assert not es_ruido({"titulo": "Pepe Auth: «La oposición hoy día está liderada por Orrego y Matthei»", "canal": "rss",
                         "fuente": "El Líbero", "enlace": "https://ellibero.cl/actualidad/pepe-auth/"})


def test_wordpress_lee_paginas_hasta_la_fecha(monkeypatch):
    from afluentes import recolectar_medios as rm

    class R:
        def __init__(self, datos, codigo=200):
            self.datos, self.status_code = datos, codigo
        def json(self):
            return self.datos
        def raise_for_status(self):
            pass

    hoy = rm.hoy().isoformat()
    viejo = "2000-01-01"
    paginas = {1: [{"date": hoy + "T10:00:00", "title": {"rendered": "Uno &#8220;dos&#8221; <b>tres</b> cuatro"}, "link": "a"}] * 100,
               2: [{"date": viejo + "T10:00:00", "title": {"rendered": "Viejo"}, "link": "b"}] * 100}
    pedidas = []

    class S:
        def get(self, url, **kw):
            import re
            n = int(re.search(r"[?&]page=(\d+)", url).group(1))
            pedidas.append(n)
            return R(paginas.get(n, []))
    monkeypatch.setattr(rm, "sesion", lambda: S())
    items = rm.rss_propio("https://x.cl/wp-json/wp/v2/posts", 7)
    assert len(items) == 100 and items[0]["titulo"] == "Uno “dos” tres cuatro"
    assert pedidas == [1, 2]


def test_paginas_de_seccion_y_tramos_son_ruido():
    from afluentes.comun import es_ruido
    base = {"fuente": "Medio", "canal": "google", "dominio": "medio.cl"}
    for t in ["incendios de interfaz archivos", "Ley Rep - Página 23 de 23", "Noticias sobre : Gustavo Meza",
              "Nakary Borges: últimas noticias", "Leslie Ayala: Noticias y reportajes publicados",
              "Noticias de subcultura juvenil", "Hemeroteca de Noticias del 2026",
              "ADN Hoy (15/12/2026 - Tramo de 08:00 a 09:00)"]:
        assert es_ruido(base | {"titulo": t}), t
    for t in ["Noticias de Colo Colo hoy: el encontrón de Aránguiz con Garay y la condición de Boca",
              "Senado aprueba en general el proyecto de ley de archivos públicos y transparencia",
              "Gobierno anuncia bono de hasta $100 mil por hijo sin postulación"]:
        assert es_ruido(base | {"titulo": t}) is None, t



def test_fecha_al_final_no_bota_noticias_reales():
    from afluentes.comun import es_ruido
    base = {"fuente": "Medio", "canal": "google", "dominio": "medio.cl"}
    # Verificado el 28-dic-2026: la regla anterior botaba todos estos como «programa»
    for t in ["Anuncian corte de agua en Maipú para este lunes 28 de diciembre",
              "Alerta roja por calor extremo en Santiago: máximas de 37° este martes 29 de diciembre",
              "Aguas Andinas informa cortes de agua por hasta seis horas en esta comuna de Santiago HOY sábado 5 de diciembre",
              "Kast se reúne con alcaldes afectados por el Mapocho - lunes 28 de diciembre de 2026",
              "Senado vota reforma de pensiones el 06-01-2027",
              "Cómo ver el eclipse solar desde Chile y qué precauciones tomar",
              "EN VIVO | Incendio forestal en Viña del Mar: evacuan sectores altos",
              "EN VIVO | Presidente Kast realiza su tercer cambio de gabinete tras salida de Iván Poduje"]:
        assert es_ruido(base | {"titulo": t}) is None, t
    for t in ["Meganoticias Prime - Lunes 28 de diciembre", "T13 Central | Domingo 27 de diciembre de 2026",
              "Mucho Gusto - Programa completo lunes 28 de diciembre", "Ahora Noticias Central 27-12-2026",
              "¿Dónde ver Colo Colo vs U de Chile? Horario y canal", "EN VIVO: Colo Colo vs Universidad Católica",
              "🔴  EN VIVO:  Tu Día  |  Martes 15 de Diciembre  |  Canal 13",
              "EN VIVO | +NOTICIAS CENTRAL | 7 DE DICIEMBRE 2026 | ANTOFAGASTA TV",
              "NOTICIAS EN VIVO | 24 Horas Central - Miércoles 9 de diciembre 2026", "Diario 05/12/2026",
              "Horóscopo de hoy domingo 28 de diciembre", "Meganoticias A La Hora 10 de Diciembre del 2026",
              "Universidad del Bío-Bío 1 04-12-2026 Friday 04 de December de 2026 • RESULTADOS PROYECTO: X"]:
        assert es_ruido(base | {"titulo": t}) == "programa", t


def test_descartes_quedan_contados():
    from afluentes import recolectar_medios as rm
    rm.DESCARTES.clear()
    rm.EJEMPLOS_DESCARTE.clear()
    items = [{"titulo": "Meganoticias Prime - Lunes 28 de diciembre"}, {"titulo": "Gobierno anuncia bono de hasta $100 mil por hijo"}]
    assert len(rm.utiles(items, {"nombre": "Mega", "dominio": "mega.cl"}, "google")) == 1
    assert rm.DESCARTES == {"programa": 1} and rm.EJEMPLOS_DESCARTE["programa"][0].startswith("Mega: Meganoticias")



def test_paginas_de_etiqueta_son_ruido():
    from afluentes.comun import es_ruido
    base = {"fuente": "Mega", "canal": "google", "dominio": "mega.cl"}
    for t in ["Todo sobre Anglo American en video, fotos y más", "Todo sobre Contaminación río Mapocho en video, fotos y más",
              "Todo sobre anglo america"]:
        assert es_ruido(base | {"titulo": t}) == "no es noticia", t
    assert es_ruido(base | {"titulo": "Todo sobre el bono por hijo: quiénes lo reciben, cuándo se paga y cómo postular en enero"}) is None


def test_descartados_se_guardan_sin_instagram(monkeypatch, tmp_path):
    from afluentes import recolectar_medios as rm
    monkeypatch.setattr(rm, "DATOS", tmp_path)
    rm.DESCARTADOS.clear()
    rm.utiles([{"titulo": "Meganoticias Prime - Lunes 28 de diciembre"}], {"nombre": "Mega"}, "google")
    rm.utiles([{"titulo": "Horóscopo de hoy domingo 28 de diciembre"}], {"nombre": "Cuenta"}, "instagram")
    viejo = tmp_path / "descartes" / "2000-01-01.jsonl"
    viejo.parent.mkdir(parents=True)
    viejo.write_text("{}\n")
    rm.guardar_descartados()
    archivos = sorted(p.name for p in (tmp_path / "descartes").glob("*.jsonl"))
    assert len(archivos) == 1 and "2000-01-01.jsonl" not in archivos
    texto = (tmp_path / "descartes" / archivos[0]).read_text()
    assert "Meganoticias" in texto and "Horóscopo" not in texto



def test_reglas_de_la_prueba_de_dos_semanas():
    from afluentes.comun import es_ruido
    base = {"fuente": "Medio", "canal": "google", "dominio": "medio.cl"}
    for t in ["Programación de Hockey sobre césped para 26 de jul. de 2027",
              "Programación de Mega para este domingo 27 de diciembre: Conoce el horario de Volverías con tu Ex? 2",
              "Fulham vs. Brighton (26 de Dic., 2026) Estadísticas del equipo", "Resumen del partido Titans 20-14 Colts (20 de Dic., 2026)",
              "Jet Set - Capítulo 82", "Gran Hermano Chile | Capítulo 6 | Temporada 3",
              "Sorteo 3320 del Kino entregó premios de $1,4 millones: revisa los ganadores de este viernes"]:
        assert es_ruido(base | {"titulo": t}) == "programa", t
    for t in ["Andrea sufrirá descompensación tras ver la pieza de Javier sin sus juguetes en el capítulo 87 de La Baronesa",
              "Los Bronces: gobierno reporta avances en medidas de mitigación, pero advierte que dejamos de creerle a la empresa",
              "Avance del dengue por fenómeno de El Niño: quiénes son las víctimas preferidas de los mosquitos"]:
        assert es_ruido(base | {"titulo": t}) is None, t


def test_historico_casi_vacio_falla():
    from afluentes.historico_gdelt import fallo
    assert fallo({"consultas": 1025, "vacias": 990, "limitadas": 543, "fallidas": 0, "detenido": False})
    assert fallo({"consultas": 100, "vacias": 85, "limitadas": 0, "fallidas": 0, "detenido": False})
    assert fallo({"consultas": 100, "vacias": 30, "limitadas": 2, "fallidas": 0, "detenido": False}) == ""
