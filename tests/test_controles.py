import datetime as dt

from afluentes import main


def _datos(por_ia=95, activas=400, fuentes=566):
    return {"agenda": {"por_ia": por_ia}, "kpis": {"fuentes": fuentes, "fuentes_activas": activas}}


def test_controles_pasan_y_fallan(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATOS", tmp_path)
    (tmp_path / "articulos").mkdir()
    hoy = dt.date(2026, 12, 16)
    for d in range(1, 30):
        dia = hoy - dt.timedelta(days=d)
        n = 30 if d == 1 else 100
        (tmp_path / "articulos" / f"{dia.isoformat()}.jsonl").write_text("{}\n" * n)
    p = main.controles(_datos(), {"palabras": 0}, 20, hoy)
    assert len(p) == 1 and "ayer" in p[0]
    p = main.controles(_datos(por_ia=40, activas=100), {"palabras": 10}, 20, hoy)
    assert len(p) == 4


def test_fin_de_semana_no_bloquea(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATOS", tmp_path)
    (tmp_path / "articulos").mkdir()
    hoy = dt.date(2026, 12, 21)  # lunes: ayer fue domingo
    for d in range(1, 30):
        dia = hoy - dt.timedelta(days=d)
        n = 50 if dia.weekday() >= 5 else 100   # fines de semana: la mitad
        (tmp_path / "articulos" / f"{dia.isoformat()}.jsonl").write_text("{}\n" * n)
    assert main.controles(_datos(), {"palabras": 0}, 20, hoy) == []
