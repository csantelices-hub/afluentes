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
    serie = [("d", 1)] * 60 + [("d", 0)] * 3 + [("d", 9), ("d", 4), ("d", 2), ("d", 1)]
    r = pico_serie(serie)
    assert r["indice"] == 9.0 and r["anterior"] == 1.0
    assert pico_serie([("d", 0)] * 70)["indice"] is None


def test_cifras_sin_respaldo():
    from afluentes import lectura
    datos = {"agenda": [{"tema": "Salud", "peso": 12.4, "inclinacion": 0.35}]}
    lec = {"puntos": ["Salud pesa 12,4 % de la agenda", "La derecha llega a 35 %"], "analisis": [{"titulo": "x", "texto": "Sube a 47 %"}]}
    assert lectura.cifras_sin_respaldo(lec, datos) == ["47 %"]
