import datetime as dt
import json

from afluentes import main


def _datos(por_ia=95, activas=400, fuentes=566):
    return {"agenda": {"por_ia": por_ia}, "kpis": {"fuentes": fuentes, "fuentes_activas": activas}}


def _preparar(tmp_path, monkeypatch, conteos: dict, fuentes=("Medio A",)):
    """conteos: {fecha: (publicaciones de medios, publicaciones de instagram)}"""
    monkeypatch.setattr(main, "DATOS", tmp_path)
    monkeypatch.setattr(main.recolectar_medios, "todas_las_fuentes",
                        lambda: iter([("medios", {"nombre": f}) for f in fuentes]))
    (tmp_path / "articulos").mkdir(exist_ok=True)
    for dia, (web, ig) in conteos.items():
        filas = [{"fuente": fuentes[0], "canal": "google"}] * web + [{"fuente": fuentes[0], "canal": "instagram"}] * ig
        (tmp_path / "articulos" / f"{dia.isoformat()}.jsonl").write_text("".join(json.dumps(f) + "\n" for f in filas))


def test_controles_pasan_y_fallan(tmp_path, monkeypatch):
    hoy = dt.date(2026, 12, 16)
    _preparar(tmp_path, monkeypatch, {hoy - dt.timedelta(days=d): (30 if d == 1 else 100, 0) for d in range(1, 9)})
    p = main.controles(_datos(), {"palabras": 0}, 20, hoy)
    assert len(p) == 1 and "ayer" in p[0]
    p = main.controles(_datos(por_ia=40, activas=100), {"palabras": 10}, 20, hoy)
    assert len(p) == 4


def test_fin_de_semana_no_es_caida(tmp_path, monkeypatch):
    # Domingo con la mitad de un día hábil: igual que los domingos anteriores, no debe bloquear.
    lunes = dt.date(2026, 12, 21)
    conteos = {}
    for d in range(1, 23):
        dia = lunes - dt.timedelta(days=d)
        conteos[dia] = (40 if dia.weekday() >= 5 else 100, 0)
    _preparar(tmp_path, monkeypatch, conteos)
    assert main.controles(_datos(), {"palabras": 0}, 20, lunes) == []


def test_instagram_atrasado_no_cuenta(tmp_path, monkeypatch):
    # Instagram llega por tandas: que ayer tenga poco Instagram no es una caída de la recolección.
    hoy = dt.date(2026, 12, 16)
    _preparar(tmp_path, monkeypatch, {hoy - dt.timedelta(days=d): (100, 5 if d == 1 else 900) for d in range(1, 9)})
    assert main.controles(_datos(), {"palabras": 0}, 20, hoy) == []


def test_fuentes_sacadas_no_cuentan(tmp_path, monkeypatch):
    # Una fuente que ya no está en la configuración no infla lo «habitual».
    hoy = dt.date(2026, 12, 16)
    _preparar(tmp_path, monkeypatch, {hoy - dt.timedelta(days=d): (100, 0) for d in range(1, 9)})
    sacada = [{"fuente": "Medio sacado", "canal": "google"}] * 500
    for d in range(2, 9):
        ruta = tmp_path / "articulos" / f"{(hoy - dt.timedelta(days=d)).isoformat()}.jsonl"
        ruta.write_text(ruta.read_text() + "".join(json.dumps(f) + "\n" for f in sacada))
    assert main.controles(_datos(), {"palabras": 0}, 20, hoy) == []


def test_feriados_chile():
    f = main.feriados_chile
    assert dt.date(2026, 12, 25) in f(2026) and dt.date(2027, 1, 1) in f(2027)
    assert {dt.date(2026, 4, 3), dt.date(2026, 4, 4)} <= f(2026)        # Viernes y Sábado Santo
    assert {dt.date(2027, 3, 26), dt.date(2027, 3, 27)} <= f(2027)
    assert dt.date(2026, 6, 29) in f(2026)                               # lunes: no se mueve
    assert dt.date(2027, 6, 28) in f(2027) and dt.date(2027, 6, 29) not in f(2027)  # martes → lunes
    assert dt.date(2026, 10, 12) in f(2026)                              # lunes
    assert dt.date(2027, 10, 11) in f(2027)                              # martes → lunes
    assert dt.date(2028, 10, 9) in f(2028)                               # jueves 12 → lunes 9
    assert dt.date(2028, 10, 27) in f(2028)                              # 31 martes → viernes 27
    assert dt.date(2029, 9, 17) in f(2029)                               # 18 martes → lunes 17
    assert dt.date(2026, 12, 26) not in f(2026)
    assert dt.date(2027, 4, 11) in f(2027, ["2027-04-11"])


def test_feriado_baja_el_minimo(tmp_path, monkeypatch):
    # El 25-dic-2026 se guardó 47 % de lo habitual y la corrida del 26 no publicó: un feriado no es una caída.
    hoy = dt.date(2026, 12, 26)
    _preparar(tmp_path, monkeypatch, {hoy - dt.timedelta(days=d): (47 if d == 1 else 100, 0) for d in range(1, 23)})
    assert main.controles(_datos(), {"palabras": 0}, 20, hoy) == []
    # Pero si ayer casi no llegó nada, aunque sea feriado, sigue bloqueando.
    _preparar(tmp_path, monkeypatch, {hoy - dt.timedelta(days=d): (10 if d == 1 else 100, 0) for d in range(1, 23)})
    p = main.controles(_datos(), {"palabras": 0}, 20, hoy)
    assert len(p) == 1 and "feriado" in p[0]
    # El mismo 47 % un día cualquiera sí bloquea.
    hoy = dt.date(2026, 12, 17)
    _preparar(tmp_path, monkeypatch, {hoy - dt.timedelta(days=d): (47 if d == 1 else 100, 0) for d in range(1, 23)})
    assert len(main.controles(_datos(), {"palabras": 0}, 20, hoy)) == 1
