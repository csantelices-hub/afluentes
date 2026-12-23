"""Pruebas de los cambios de robustez: escritura segura, 429 y presupuesto de Instagram."""
import importlib
import json
import os
import tempfile
from pathlib import Path

import pytest


@pytest.fixture()
def datos(monkeypatch):
    d = tempfile.mkdtemp()
    monkeypatch.setenv("AFLUENTES_DATOS", d)
    import afluentes.comun as comun
    import afluentes.recolectar_medios as rm
    import afluentes.instagram as ig
    for m in (comun, rm, ig):
        importlib.reload(m)
    return Path(d), comun, rm, ig


def test_escritura_atomica(datos):
    d, comun, _, _ = datos
    ruta = d / "x" / "a.json"
    comun.escribir_json(ruta, {"a": 1})
    comun.escribir_json(ruta, {"a": 2})
    assert json.loads(ruta.read_text()) == {"a": 2}
    assert not list(ruta.parent.glob("*.tmp"))


class _Resp:
    def __init__(self, status, contenido=b"<rss><channel></channel></rss>", headers=None):
        self.status_code, self.content, self.headers = status, contenido, headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def test_feed_espera_ante_429(datos, monkeypatch):
    _, comun, rm, _ = datos
    respuestas = [_Resp(429, headers={"Retry-After": "0"}), _Resp(200)]
    monkeypatch.setattr(comun.sesion(), "get", lambda *a, **k: respuestas.pop(0))
    monkeypatch.setattr(rm, "sesion", comun.sesion)
    monkeypatch.setattr(rm.time, "sleep", lambda s: None)
    rm._feed("https://news.google.com/rss", esperas_429=2)
    assert not respuestas


def test_feed_se_rinde_tras_429(datos, monkeypatch):
    _, comun, rm, _ = datos
    monkeypatch.setattr(comun.sesion(), "get", lambda *a, **k: _Resp(429, headers={"Retry-After": "0"}))
    monkeypatch.setattr(rm, "sesion", comun.sesion)
    monkeypatch.setattr(rm.time, "sleep", lambda s: None)
    with pytest.raises(rm.Limitado):
        rm._feed("https://news.google.com/rss", esperas_429=1)


class _GraphFalso:
    """Responde bien, salvo cuentas 'inexistente' (error 110) y corta por tope tras `tope` consultas."""
    yo, uso = "1", 0

    def __init__(self, tope=10_000):
        self.tope, self.llamadas = tope, 0

    def get(self, ruta, **params):
        self.llamadas += 1
        if self.llamadas > self.tope:
            raise RuntimeError("4: (#4) Application request limit reached")
        if "inexistente" in params["fields"]:
            raise RuntimeError("110: Invalid user id")
        return {"business_discovery": {"followers_count": 10, "media": {"data": []}}}


def _fuentes(n, malas=()):
    return [("n1", {"nombre": f"F{i}", "instagram": ("inexistente" if i in malas else f"cuenta{i}")}) for i in range(n)]


def test_instagram_respeta_presupuesto_y_tope(datos, monkeypatch):
    _, comun, rm, ig = datos
    monkeypatch.setattr(ig, "todas_las_fuentes", lambda: _fuentes(30))
    monkeypatch.setattr(ig, "ajustes", lambda: {"instagram_consultas_por_corrida": 12})
    monkeypatch.setattr(ig.time, "sleep", lambda s: None)
    est = ig.referentes(g=_GraphFalso())["instagram"]
    assert est["consultas"] == 12 and est["pendientes"] == 18 and est["cuentas_con_error"] == 0
    # Tope de Meta a mitad: se detiene sin marcar errores
    est = ig.referentes(g=_GraphFalso(tope=5))["instagram"]
    assert est["cuentas_con_error"] == 0 and est["parada"].startswith("Meta cortó")


def test_instagram_pausa_cuentas_inexistentes(datos, monkeypatch):
    _, comun, rm, ig = datos
    monkeypatch.setattr(ig, "todas_las_fuentes", lambda: _fuentes(5, malas={2}))
    monkeypatch.setattr(ig, "ajustes", lambda: {"instagram_consultas_por_corrida": 50})
    monkeypatch.setattr(ig.time, "sleep", lambda s: None)
    assert ig.referentes(g=_GraphFalso())["instagram"]["cuentas_con_error"] == 1
    est = ig.referentes(g=_GraphFalso())["instagram"]
    # la inexistente queda en pausa; las otras 4 no tienen publicaciones y ya se revisaron hoy: no se repiten
    assert est["en_pausa"] == 1 and est["consultas"] == 0 and est["al_dia"] == 4


def test_instagram_revisa_menos_las_cuentas_inactivas():
    import datetime as dt
    from afluentes.instagram import toca_revisar
    hoy = dt.date(2026, 12, 22)
    activa = {"revisado": "2026-12-21", "cuenta": "a", "diagnostico": {"mas_reciente": "2026-12-20"}}
    tibia = {"revisado": "2026-12-20", "cuenta": "b", "diagnostico": {"mas_reciente": "2026-11-20"}}
    muerta = {"revisado": "2026-12-18", "cuenta": "c", "diagnostico": {"mas_reciente": "2017-06-15"}}
    assert toca_revisar(activa, "a", hoy)
    assert not toca_revisar(tibia, "b", hoy) and toca_revisar(tibia, "b", dt.date(2026, 12, 24))
    assert not toca_revisar(muerta, "c", hoy) and toca_revisar(muerta, "c", dt.date(2026, 12, 25))
    assert toca_revisar(muerta, "c_nueva", hoy)  # cambió la cuenta: se revisa ya
    assert toca_revisar({}, "x", hoy)            # nunca revisada


def test_vias_que_no_sirven_se_prueban_una_vez_por_semana(monkeypatch):
    import datetime as dt
    from afluentes import recolectar_medios as rm
    hoy = dt.date(2026, 12, 23)
    monkeypatch.setattr(rm, "hoy", lambda: hoy)
    assert rm._toca({}, "rss_fallas", 3, "rss_probado")
    assert rm._toca({"rss_fallas": 2, "rss_probado": "2026-12-22"}, "rss_fallas", 3, "rss_probado")
    assert not rm._toca({"rss_fallas": 3, "rss_probado": "2026-12-22"}, "rss_fallas", 3, "rss_probado")
    assert rm._toca({"rss_fallas": 9, "rss_probado": "2026-12-16"}, "rss_fallas", 3, "rss_probado")  # una vez por semana
    assert not rm._toca({"google_vacio": 14, "google_probado": "2026-12-20"}, "google_vacio", 14, "google_probado")


def test_guardar_descarta_fechas_viejas_salvo_instagram(tmp_path, monkeypatch):
    import datetime as dt
    from afluentes import recolectar_medios as rm
    monkeypatch.setattr(rm, "DATOS", tmp_path)
    (tmp_path / "articulos").mkdir()
    monkeypatch.setattr(rm, "hoy", lambda: dt.date(2026, 12, 23))
    monkeypatch.setattr(rm, "es_ruido", lambda it: False)
    base = {"fuente": "F", "nicho": "x"}
    items = [base | {"titulo": "Nota de hoy", "enlace": "a", "fecha": "2026-12-23", "canal": "google"},
             base | {"titulo": "Nota de 2024 mal fechada", "enlace": "b", "fecha": "2024-07-25", "canal": "google"},
             base | {"titulo": "Post de hace 10 días", "enlace": "c", "fecha": "2026-12-13", "canal": "instagram"}]
    assert rm.guardar(items) == 2
    assert not (tmp_path / "articulos" / "2024-07-25.jsonl").exists()
    assert (tmp_path / "articulos" / "2026-12-13.jsonl").exists()


def test_silenciosas_separa_errores_de_fuentes_que_publican_poco(tmp_path, monkeypatch):
    import json
    from afluentes import recolectar_medios as rm
    salud = tmp_path / "salud.json"
    salud.write_text(json.dumps({
        "A": {"nicho": "n", "canales": {"youtube": {"ultimo_dato": None, "error": "HTTPError: 404"}}},
        "B": {"nicho": "n", "canales": {"web": {"ultimo_dato": "2026-11-01", "error": None}}}}))
    monkeypatch.setattr(rm, "SALUD", salud)
    monkeypatch.setattr(rm, "todas_las_fuentes", lambda: [("n", {"nombre": "A", "youtube": "@a"}), ("n", {"nombre": "B", "dominio": "b.cl"})])
    s = rm.silenciosas(7)
    assert [(x["fuente"], x["tipo"]) for x in s] == [("A", "error"), ("B", "poco")]


def test_posts_a_pedir_sube_a_50_si_la_lectura_vino_cortada():
    from afluentes.instagram import posts_a_pedir
    assert posts_a_pedir({}) == 25
    cortada = {"diagnostico": {"entregadas": 25, "pedidas": 25, "viejas": 0, "mas_antigua": "2026-12-22", "limite": "2026-12-21"}}
    assert posts_a_pedir(cortada) == 50
    completa = {"diagnostico": {"entregadas": 25, "pedidas": 25, "viejas": 10, "mas_antigua": "2026-12-10", "limite": "2026-12-21"}}
    assert posts_a_pedir(completa) == 25
    sigue = {"diagnostico": {"entregadas": 50, "pedidas": 50, "viejas": 12, "mas_antigua": "2026-12-19", "limite": "2026-12-21"}}
    assert posts_a_pedir(sigue) == 50
    baja = {"diagnostico": {"entregadas": 50, "pedidas": 50, "viejas": 40, "mas_antigua": "2026-12-10", "limite": "2026-12-21"}}
    assert posts_a_pedir(baja) == 25
