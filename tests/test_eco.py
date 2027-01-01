import datetime as dt

import pytest

from afluentes import eco, instagram, metricas

HOY = dt.date(2026, 12, 31)


def ig(fuente, dias_atras, inter, nicho="hogar"):
    return {"fuente": fuente, "nicho": nicho, "canal": "instagram", "interacciones": inter,
            "fecha": (HOY - dt.timedelta(days=dias_atras)).isoformat()}


def historia(cuentas=30, publicaciones=25, semana=6):
    """Cada cuenta recibe siempre lo suyo: la 1 recibe 100; la 30, 3.000."""
    h = []
    for c in range(1, cuentas + 1):
        h += [ig(f"C{c}", 7 + k % 20, 100 * c + (k % 5) * c) for k in range(publicaciones)]
        h += [ig(f"C{c}", 1 + k % 6, 100 * c + (k % 5) * c) for k in range(semana)]
    return h


@pytest.fixture
def base():
    return eco.preparar(HOY, historia())


def test_lo_normal_es_uno_sea_grande_o_chica(base):
    chicas = [ig(f"C{c}", 3, 102 * c) for c in range(1, 7)]
    grandes = [ig(f"C{c}", 3, 102 * c) for c in range(25, 31)]
    a, b = eco.de_narrativa(chicas, base), eco.de_narrativa(grandes, base)
    assert a["valor"] == b["valor"] == 1.0
    assert a["lectura"] == b["lectura"] == "sin_diferencia"


def test_el_triple_se_nota_aunque_las_cuentas_sean_chicas(base):
    r = eco.de_narrativa([ig(f"C{c}", 3, 300 * c) for c in range(1, 7)], base)
    assert r["lectura"] == "mas" and 2.7 < r["valor"] < 3.1
    r = eco.de_narrativa([ig(f"C{c}", 3, 30 * c) for c in range(1, 7)], base)
    assert r["lectura"] == "menos"


def test_una_cuenta_enorme_no_decide_el_eco_pero_se_nombra(base):
    arts = [ig(f"C{c}", 3, 102 * c) for c in range(1, 7)] + [ig("C30", 3, 900_000)]
    r = eco.de_narrativa(arts, base)
    assert r["valor"] == 1.0 and r["lectura"] == "sin_diferencia"
    assert r["mayor"] == {"fuente": "C30", "parte": 1.0}


def test_pocas_cuentas_no_dan_cifra(base):
    r = eco.de_narrativa([ig(f"C{c}", 3, 900 * c) for c in range(1, 5)], base)
    assert r["estado"] == "pocas_cuentas" and "valor" not in r and r["cuentas"] == 4


def test_sin_instagram(base):
    assert eco.de_narrativa([ig("C1", 3, 100) | {"canal": "google"}], base) == {"estado": "sin_instagram"}


def test_poca_historia_o_casi_sin_reacciones_no_es_referencia():
    h = historia() + [ig("Nueva", 10, 500)] * 5 + [ig("Vacia", 10, 2)] * 40
    normal = eco.preparar(HOY, h)["normal"]
    assert "Nueva" not in normal and "Vacia" not in normal and "C1" in normal


def test_una_semana_en_que_todo_recibe_mas_no_infla_el_eco():
    """El 25-dic-2026 todas las cuentas recibieron cerca de 1,5 veces lo habitual."""
    h = [a | {"interacciones": a["interacciones"] * 3} if a["fecha"] >= "2026-12-25" else a for a in historia()]
    r = eco.de_narrativa([ig(f"C{c}", 3, 306 * c) for c in range(1, 7)], eco.preparar(HOY, h))
    assert r["valor"] == 1.0 and r["lectura"] == "sin_diferencia"


def test_lo_de_hoy_no_se_mide(base):
    r = eco.de_narrativa([ig(f"C{c}", 0, 1) for c in range(1, 9)], base)
    assert r["estado"] == "pocas_cuentas" and r["medidas"] == 0


def test_sin_dato_no_es_cero(base):
    ocultas = [ig(f"C{c}", 3, None) for c in range(1, 7)]
    assert eco.de_narrativa(ocultas, base) == {"estado": "sin_instagram"}
    arts = [ig(f"C{c}", 3, 102 * c) for c in range(1, 7)]
    assert eco.de_narrativa(arts + ocultas, base)["valor"] == 1.0


def test_instagram_guarda_sin_dato_si_la_cuenta_oculta_los_me_gusta(tmp_path, monkeypatch):
    class G:
        uso, yo = 0, "1"

        def get(self, *a, **k):
            m = {"caption": "Marcha por el agua en Petorca reunió a cientos", "timestamp": f"{instagram.hoy()}T10:00:00+0000",
                 "permalink": "https://x/1", "comments_count": 7}
            return {"business_discovery": {"followers_count": 9, "media": {"data": [
                m, m | {"permalink": "https://x/2", "like_count": 10}, m | {"permalink": "https://x/3", "like_count": 0}]}}}

    monkeypatch.setattr(instagram, "SALUD", tmp_path / "s.json")
    monkeypatch.setattr(instagram, "todas_las_fuentes", lambda: [("hogar", {"nombre": "A", "instagram": "a"})])
    guardado = []
    monkeypatch.setattr(instagram, "guardar", lambda items: guardado.extend(items) or len(items))
    instagram.referentes(g=G())
    assert [a["interacciones"] for a in guardado] == [None, 17, 7]


def test_no_inventa_diferencias_en_temas_al_azar(monkeypatch):
    import random
    monkeypatch.setattr(eco, "SORTEOS", 400)
    rng = random.Random(7)
    h = [a | {"interacciones": int(a["interacciones"] * rng.lognormvariate(0, 1.2))} for a in historia(cuentas=40, semana=12)]
    b = eco.preparar(HOY, h)
    semana = {}
    for a in h:
        if "2026-12-25" <= a["fecha"] < "2026-12-31":
            semana.setdefault(a["fuente"], []).append(a)
    con = lambda x: [a | {"interacciones": a["interacciones"] * x} for f in rng.sample(sorted(semana), 20) for a in rng.sample(semana[f], 1)]
    nada = [eco.de_narrativa(con(1), b)["lectura"] for _ in range(60)]
    triple = [eco.de_narrativa(con(3), b)["lectura"] for _ in range(20)]
    assert nada.count("sin_diferencia") >= 57
    assert triple.count("mas") >= 16 and "menos" not in triple


# ---------- dónde apareció primero ----------
def web(nicho, fecha, fuente=None):
    return {"nicho": nicho, "fecha": fecha, "fuente": fuente or nicho}


INICIO = "2026-12-25"


def test_ya_circulaba_no_tiene_origen():
    r = metricas.aparicion([web("derecha", "2026-12-25"), web("hogar", "2026-12-25"), web("fe", "2026-12-28")], INICIO)
    assert r["estado"] == "ya_circulaba"


def test_varios_nichos_a_la_vez():
    r = metricas.aparicion([web("derecha", "2026-12-28"), web("hogar", "2026-12-28"), web("fe", "2026-12-30")], INICIO)
    assert r == {"estado": "varios", "fecha": "2026-12-28", "nichos": ["derecha", "hogar"]}


def test_primero_pide_dos_fuentes_del_mismo_nicho_antes_que_el_resto():
    dos = [web("derecha", "2026-12-27", "A"), web("derecha", "2026-12-27", "B"), web("hogar", "2026-12-28")]
    r = metricas.aparicion(dos, INICIO)
    assert r["estado"] == "primero" and r["nichos"] == ["derecha"]


def test_una_publicacion_suelta_no_fija_el_origen():
    """Desempleo, 31-dic-2026: una publicación del 26 hacía «entrar» por izquierda una cifra que salió el 30."""
    arts = [web("izquierda", "2026-12-26")] + [web(n, "2026-12-30") for n in ("finanzas", "regiones", "medios")]
    r = metricas.aparicion(arts, INICIO)
    assert r["estado"] == "varios" and r["fecha"] == "2026-12-30"
    # Ni hace que «ya circulara» algo que partió después.
    r = metricas.aparicion([web("regiones", "2026-12-25")] + arts[1:], INICIO)
    assert r["estado"] == "varios" and r["fecha"] == "2026-12-30"


def test_los_medios_generales_cuentan_como_lugar_donde_aparecio():
    """No es un nicho alcanzado, pero si un medio lo publicó el mismo día no se puede decir que partió en otro nicho."""
    r = metricas.aparicion([web("medios", "2026-12-27"), web("hogar", "2026-12-27"), web("fe", "2026-12-29")], INICIO)
    assert r["estado"] == "varios"


def test_un_solo_nicho_y_sin_publicaciones():
    assert metricas.aparicion([web("fe", "2026-12-29", "A"), web("fe", "2026-12-30", "B")], INICIO)["estado"] == "un_nicho"
    assert metricas.aparicion([], INICIO)["estado"] == "sin_dato"
