import datetime as dt

from afluentes import actores, agenda, comparacion


def _pubs(fuente, canal, n, tema, nicho="medios", actor=None):
    return [{"fuente": fuente, "canal": canal, "nicho": nicho, "tema": tema, "titulo": f"{fuente} {i}",
             "actores": [actor] if actor else [], "fecha": "2026-12-20"} for i in range(n)]


def _ajustes(monkeypatch, **extra):
    cfg = {"peso_fuente": "raiz", "tope_fuente": None,
           "comparacion": {"min_cobertura": 0.7, "min_fuentes": 0.6, "parte_canal": 0.15, "razon_volumen": [0.5, 2.0]}}
    cfg.update(extra)
    monkeypatch.setattr(comparacion, "ajustes", lambda: cfg)
    monkeypatch.setattr(agenda, "ajustes", lambda: cfg)


def test_mas_volumen_de_una_fuente_no_parece_alza(monkeypatch):
    _ajustes(monkeypatch)
    # Instagram triplica su volumen (otra frecuencia de recolección), pero habla de lo mismo
    previos = _pubs("A", "instagram", 10, "economia") + _pubs("B", "google", 10, "seguridad")
    arts = _pubs("A", "instagram", 30, "economia") + _pubs("B", "google", 10, "seguridad")
    comp = comparacion.panel(arts, previos)
    cmp_ = agenda._comparable(comp)
    assert abs(cmp_["actual"][0]["economia"] - cmp_["previa"][0]["economia"]) < 1e-9
    # y el control lo detecta: Instagram cambió de 10 a 30 publicaciones en las mismas fuentes
    ok, motivo = comparacion.confiable(comp["info"], dt.date(2027, 1, 10))
    assert not ok and "Instagram" in motivo


def test_cambio_real_de_tema_si_se_ve(monkeypatch):
    _ajustes(monkeypatch)
    previos = _pubs("A", "google", 10, "economia") + _pubs("B", "google", 10, "seguridad")
    arts = _pubs("A", "google", 5, "economia") + _pubs("A", "google", 5, "medio_ambiente") + _pubs("B", "google", 10, "seguridad")
    comp = comparacion.panel(arts, previos)
    assert comparacion.confiable(comp["info"], dt.date(2027, 1, 10)) == (True, "")
    cmp_ = agenda._comparable(comp)
    assert cmp_["actual"][0]["medio_ambiente"] > 20 and cmp_["previa"][0].get("medio_ambiente", 0) == 0


def test_fuentes_nuevas_no_cuentan_en_la_comparacion(monkeypatch):
    _ajustes(monkeypatch)
    previos = _pubs("A", "google", 10, "economia")
    arts = _pubs("A", "google", 10, "economia") + _pubs("Nueva", "google", 2, "salud")
    comp = comparacion.panel(arts, previos)
    assert {a["fuente"] for a in comp["arts"]} == {"A"}


def test_en_revision_hasta_una_fecha(monkeypatch):
    _ajustes(monkeypatch, en_revision_hasta={"comparacion": dt.date(2026, 12, 29)})
    previos = _pubs("A", "google", 10, "economia")
    comp = comparacion.panel(previos, previos)
    assert comparacion.confiable(comp["info"], dt.date(2026, 12, 23))[0] is False
    assert comparacion.confiable(comp["info"], dt.date(2026, 12, 29))[0] is True


def test_actor_no_sube_porque_su_fuente_publica_mas(monkeypatch):
    _ajustes(monkeypatch)
    monkeypatch.setattr(actores, "marcar", lambda xs: None)
    monkeypatch.setattr(actores, "tipos", lambda: {})
    previos = _pubs("A", "instagram", 20, "economia", actor="Kast") + _pubs("B", "google", 20, "seguridad")
    arts = _pubs("A", "instagram", 60, "economia", actor="Kast") + _pubs("B", "google", 20, "seguridad")
    comp = comparacion.panel(arts, previos)
    kast = next(x for x in actores.semana(arts, previos, comp=comp) if x["nombre"] == "Kast")
    assert kast["cambio_pct"] == 0
    # sin comparación válida no hay porcentaje
    kast = next(x for x in actores.semana(arts, previos, comp=None) if x["nombre"] == "Kast")
    assert kast["cambio_pct"] is None and kast["nuevo"] is False
