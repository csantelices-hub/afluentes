from afluentes import embudo


def _historia(n=7, **valores):
    base = {"semana": 10000, "candidatas": 28, "publicadas": 12, "descartadas_filtro": 800}
    base.update(valores)
    return {f"2026-12-{10 + k:02d}": dict(base) for k in range(n)}


def test_sin_historia_no_avisa():
    assert embudo.revisar({"semana": 10}, _historia(n=3)) == []


def test_avisa_caidas_y_alzas():
    problemas = embudo.revisar({"semana": 4000, "candidatas": 27, "publicadas": 12, "descartadas_filtro": 2000},
                               _historia())
    assert len(problemas) == 2
    assert any("publicaciones de la semana" in p for p in problemas)
    assert any("filtro de ruido" in p and "doble" in p for p in problemas)


def test_registrar_guarda_y_avisa_minuta(tmp_path, monkeypatch):
    monkeypatch.setattr(embudo, "RUTA", tmp_path / "embudo.json")
    avisos = embudo.registrar("2026-12-29", {"semana": 1}, {"por": "plantilla", "motivo": "cifras sin respaldo"})
    assert avisos and avisos[0]["tipo"] == "embudo" and "plantilla" in avisos[0]["texto"]
    assert (tmp_path / "embudo.json").exists()
