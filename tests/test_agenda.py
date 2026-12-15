from afluentes import agenda, metricas


def test_por_palabras():
    assert agenda.por_palabras("Sequía en Petorca: vecinos sin agua potable") == "medio_ambiente"
    assert agenda.por_palabras("Detienen a banda de narcotráfico en Antofagasta") == "seguridad"
    assert agenda.por_palabras("Colo Colo gana la Copa Chile") == "deporte_espectaculos"
    assert agenda.por_palabras("Un día cualquiera") == agenda.OTROS


def art(f, n, tema):
    return {"fuente": f, "nicho": n, "tema": tema, "titulo": "x", "enlace": f + tema, "fecha": "2026-12-10"}


def test_inclinacion():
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
