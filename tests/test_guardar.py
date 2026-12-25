from afluentes import recolectar_medios as rm


def _it(titulo, enlace, fuente="Medio", canal="google", **kw):
    return {"titulo": titulo, "enlace": enlace, "fecha": "2026-12-15", "fuente": fuente, "nicho": "regiones",
            "canal": canal, "dominio": "medio.cl"} | kw


def test_no_repite_titular_con_otro_enlace(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, "DATOS", tmp_path)
    monkeypatch.setattr(rm, "hoy", lambda: __import__("datetime").date(2026, 12, 16))  # fechas fijas: no envejecen
    t = "Gobierno anuncia nuevo plan de vivienda para familias de regiones"
    assert rm.guardar([_it(t, "https://a/1"), _it(t, "https://a/2"), _it(t, "https://a/3", fuente="Otro")]) == 2


def test_actualiza_interacciones(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, "DATOS", tmp_path)
    monkeypatch.setattr(rm, "hoy", lambda: __import__("datetime").date(2026, 12, 16))  # fechas fijas: no envejecen
    t = "Video con muchas vistas sobre la sequía en el norte de Chile"
    rm.guardar([_it(t, "https://y/1", canal="youtube", vistas=10)])
    assert rm.guardar([_it(t, "https://y/1", canal="youtube", vistas=500)]) == 0
    assert rm.leer_jsonl(tmp_path / "articulos" / "2026-12-15.jsonl")[0]["vistas"] == 500


def test_silencio_raro():
    from afluentes.recolectar_medios import silencio_raro
    assert not silencio_raro(None) and not silencio_raro(0.0) and not silencio_raro(0.6)  # publica poco: normal
    assert silencio_raro(1.0) and silencio_raro(115.8)                                   # suele traer: aviso
