import datetime as dt
import json

from afluentes import continuidad


def _n(nombre, enlaces):
    return {"nombre": nombre, "resumen": "", "articulos": [{"enlace": e, "fuente": "x", "titulo": e} for e in enlaces]}


def test_titulo_fijo_entre_dias(tmp_path, monkeypatch):
    monkeypatch.setattr(continuidad, "RUTA", tmp_path / "r.json")
    monkeypatch.setattr(continuidad, "correcciones", lambda: {"ejemplos": []})
    monkeypatch.setattr(continuidad, "preguntar_claude",
                        lambda *a, **k: json.dumps({"0": "Contaminación del río Mapocho", "1": "Ataque a Cuba"}))
    d1 = [_n("Derrame de Los Bronces en el Mapocho", "abcdef"), _n("EE.UU. bombardea La Habana", "uvwxyz")]
    assert continuidad.asignar(d1, dt.date(2026, 12, 28), object()) == {"siguen": 0, "nuevas": 2, "sin_titulo_ia": 0}
    # al día siguiente: la misma noticia con otro nombre comparte publicaciones (ventana de 7 días)
    d2 = [_n("SMA extiende la paralización de Los Bronces", "defghi"), _n("Elecciones en Perú", "123456")]
    monkeypatch.setattr(continuidad, "preguntar_claude", lambda *a, **k: json.dumps({"0": "Elecciones en Perú"}))
    r = continuidad.asignar(d2, dt.date(2026, 12, 29), object())
    assert r["siguen"] == 1 and r["nuevas"] == 1
    assert d2[0]["titulo"] == "Contaminación del río Mapocho" and d2[0]["dias_activa"] == 2
    assert d2[0]["desde"] == "2026-12-28"


def test_cerrada_vuelve_como_nueva(tmp_path, monkeypatch):
    monkeypatch.setattr(continuidad, "RUTA", tmp_path / "r.json")
    monkeypatch.setattr(continuidad, "correcciones", lambda: {"ejemplos": []})
    monkeypatch.setattr(continuidad, "preguntar_claude", lambda *a, **k: json.dumps({"0": "Ola de calor"}))
    continuidad.asignar([_n("Calor", "abcd")], dt.date(2026, 12, 1), object())
    otra = [_n("Calor otra vez", "abcd")]
    continuidad.asignar(otra, dt.date(2026, 12, 20), object())
    assert otra[0]["volvio_de"] and otra[0]["desde"] == "2026-12-20"


def test_correccion_de_nombre_cambia_el_titulo(tmp_path, monkeypatch):
    monkeypatch.setattr(continuidad, "RUTA", tmp_path / "r.json")
    monkeypatch.setattr(continuidad, "correcciones", lambda: {"ejemplos": [
        {"narrativa": "Reajuste del sector público aprobado", "decision": "nombre:Reajuste de sueldos públicos"}]})
    monkeypatch.setattr(continuidad, "preguntar_claude", lambda *a, **k: json.dumps({"0": "Reajuste del sector público"}))
    n = [_n("Reajuste del sector público aprobado", "abcd")]
    continuidad.asignar(n, dt.date(2026, 12, 28), object())
    assert n[0]["titulo"] == "Reajuste de sueldos públicos"


def test_sin_ia_usa_el_nombre_y_lo_anota(tmp_path, monkeypatch):
    monkeypatch.setattr(continuidad, "RUTA", tmp_path / "r.json")
    monkeypatch.setattr(continuidad, "correcciones", lambda: {"ejemplos": []})
    n = [_n("Ola de calor en la zona central", "abcd")]
    assert continuidad.asignar(n, dt.date(2026, 12, 28), None)["sin_titulo_ia"] == 1
    assert n[0]["titulo"] == "Ola de calor en la zona central"


def test_repetir_la_corrida_el_mismo_dia_no_cruza_titulos(tmp_path, monkeypatch):
    """31-dic-2026: al repetir la corrida, el desempleo quedó con el número y el título del ataque a Cuba."""
    monkeypatch.setattr(continuidad, "RUTA", tmp_path / "r.json")
    monkeypatch.setattr(continuidad, "correcciones", lambda: {"ejemplos": []})
    dia = dt.date(2026, 12, 31)
    continuidad.asignar([_n("Desempleo", "abcd"), _n("Cuba", "efgh")], dia, None)
    otra = [_n("Incendio", "ijkl"), _n("Desempleo", "abcd"), _n("Calor", "mnop")]
    continuidad.asignar(otra, dia, None)
    assert [n["titulo"] for n in otra] == ["Incendio", "Desempleo", "Calor"]
    assert len({n["id_estable"] for n in otra}) == 3
