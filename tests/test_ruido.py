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
    assert not es_ruido({"titulo": "COLMED y FONASA acuerdan mesa de trabajo para revisar aranceles",
                         "canal": "sitio", "fuente": "Colegio Médico"})
