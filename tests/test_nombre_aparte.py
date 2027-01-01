"""Cuando la IA acepta un grupo y no lo nombra (1-ene-2027: el desempleo de 9,7 %, con 30 medios, quedó fuera)."""
import json

import pytest

from afluentes import marcos

N = 10
SIN_NOMBRE = {"coherente": True, "fuera": list(range(N)), "nombre": "", "busqueda": "", "marco": "economia", "resumen": "", "ruido": "no"}
NOMBRE = {"nombre": "Desempleo baja a 9,7 %", "busqueda": "desempleo", "resumen": "El INE informó 9,7 %.", "ruido": "no"}


def grupo():
    return {"id": "econ-1", "tema": "economia", "palabras": ["desempleo"],
            "articulos": [{"fuente": f"F{i}", "nicho": "medios", "titulo": f"Nota {i} sobre el desempleo", "enlace": f"u{i}",
                           "canal": "google", "fecha": "2027-01-01"} for i in range(N)]}


@pytest.fixture
def ia(monkeypatch, tmp_path):
    """Una IA de mentira: responde en orden y anota qué se le pidió."""
    pedidos, respuestas = [], []

    def preguntar(tarea, prompt, *a, **k):
        pedidos.append("cuáles" if "¿Cuáles tratan" in prompt else "nombre" if "¿Qué noticia" in prompt else "todo")
        r = respuestas.pop(0)
        return r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)
    monkeypatch.setattr(marcos, "preguntar_claude", preguntar)
    monkeypatch.setattr(marcos, "_cliente", lambda: object())
    monkeypatch.setattr(marcos, "CACHE", tmp_path / "c.json")

    def correr(*rs):
        respuestas[:] = rs
        n = grupo()
        uso = marcos.clasificar([n])
        assert not respuestas, "quedaron respuestas sin usar"
        return n, uso["detalle"][0], pedidos
    return correr


def test_se_pide_solo_el_nombre_y_se_limpia_el_grupo(ia):
    n, d, pedidos = ia(SIN_NOMBRE, NOMBRE, {"dentro": list(range(8))})
    assert pedidos == ["todo", "nombre", "cuáles"]
    assert d["queda"] and n["nombre"] == NOMBRE["nombre"] and n["resumen"] and n["busqueda"] == "desempleo"
    assert len(n["articulos"]) == 8  # los 2 que no tratan de eso salen
    assert "el nombre se pidió aparte" in d["motivo"]


def test_tener_nombre_no_basta_si_la_mayoria_habla_de_otra_cosa(ia):
    n, d, _ = ia(SIN_NOMBRE, NOMBRE, {"dentro": [0, 1, 2]})
    assert n["descartar"] and not d["queda"] and "mezcla" in d["motivo"]


def test_lo_mismo_si_ademas_lo_marco_como_efemeride(ia):
    n, d, _ = ia(SIN_NOMBRE, NOMBRE | {"ruido": "efemeride"}, {"dentro": [0]})
    assert n["descartar"] and "mezcla" in d["motivo"]


def test_el_ruido_de_la_respuesta_defectuosa_no_cuenta(ia):
    """Ensayo del 1-ene-2027: el balance de tránsito de Navidad quedaba fuera por esa etiqueta."""
    n, d, _ = ia(SIN_NOMBRE | {"ruido": "servicio"}, NOMBRE, {"dentro": list(range(N))})
    assert d["queda"]
    n, d, _ = ia(SIN_NOMBRE, NOMBRE | {"ruido": "servicio"}, {"dentro": list(range(N))})
    assert n["descartar"] and "criterio del equipo" in d["motivo"]  # el de la respuesta buena sí


def test_si_no_se_puede_comprobar_no_se_publica(ia):
    n, d, pedidos = ia(SIN_NOMBRE, NOMBRE, "no es json", SIN_NOMBRE, NOMBRE, "no es json")
    assert n["descartar"] and n["fallo_ia"] and "falló dos veces" in d["motivo"]
    assert len(pedidos) == 6


def test_si_tampoco_le_encuentra_nombre_queda_fuera(ia):
    vacio = {"nombre": "", "busqueda": "", "resumen": ""}
    n, d, pedidos = ia(SIN_NOMBRE, vacio, SIN_NOMBRE, vacio)
    assert n["descartar"] and "falló dos veces" in d["motivo"] and pedidos == ["todo", "nombre"] * 2


def test_una_mezcla_sin_nombre_no_gasta_otra_pregunta(ia):
    n, d, pedidos = ia(SIN_NOMBRE | {"coherente": False})
    assert pedidos == ["todo"] and n["descartar"] and "mezcla" in d["motivo"]


def test_un_grupo_con_nombre_sigue_igual(ia):
    n, d, pedidos = ia(SIN_NOMBRE | NOMBRE | {"fuera": [9]})
    assert pedidos == ["todo"] and d["queda"] and d["motivo"] == "coherente" and len(n["articulos"]) == 9
