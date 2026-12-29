"""Narrativas más completas y cupos por bloque (revisión de 10 narrativas de Cata, 28-dic-2026)."""
import json

import numpy as np

from afluentes import marcos, seleccion


def _sin_equipo():
    return {"criterios": [], "ejemplos": [], "no_unir": [], "unir": []}


def _base(monkeypatch, S, respuestas):
    monkeypatch.setattr(marcos, "similitud_contenido", lambda x: np.array(S))
    monkeypatch.setattr(marcos, "_juntar", lambda g: {"nombre": " + ".join(x.get("nombre") or "(grupo)" for x in g),
                                                      "partes": len(g)})
    monkeypatch.setattr(marcos, "_muestra", lambda x: [])
    monkeypatch.setattr(marcos, "_cliente", lambda: object())
    monkeypatch.setattr(marcos, "correcciones", _sin_equipo)
    pedidos = []
    it = iter(respuestas)
    monkeypatch.setattr(marcos, "preguntar_claude", lambda t, prompt, *x: pedidos.append((t, prompt)) or next(it))
    return pedidos


def test_reacciones_seguimientos_y_prevencion_se_unen(monkeypatch):
    ns = [{"nombre": "Avisos de altas temperaturas"}, {"nombre": "Cómo protegerse del golpe de calor"},
          {"nombre": "Ataque de Estados Unidos a Cuba"}, {"nombre": "Nuevas explosiones en La Habana"}]
    S = [[1, .2, 0, 0], [.2, 1, 0, 0], [0, 0, 1, .2], [0, 0, .2, 1]]
    pedidos = _base(monkeypatch, S, [json.dumps({"0": "prevencion", "1": "seguimiento"})])
    reg = []
    salida = marcos.unir_repetidas(ns, reg)
    assert len(salida) == 2
    assert {r["relacion"] for r in reg} == {"prevencion", "seguimiento"}
    assert "\"reaccion\"" in pedidos[0][1] and "\"analisis\"" in pedidos[0][1]


def test_relato_que_menciona_decisiones_no_es_decision():
    # El prompt distingue: la decisión manda solo si una de las dos trata principalmente de ella (R1 y R2 del 28-dic).
    import inspect
    fuente = inspect.getsource(marcos.unir_repetidas)
    assert "solo menciona decisiones entre otras cosas no es decision" in fuente


def test_leyes_similares_se_unen_con_nombre_nuevo(monkeypatch):
    ns = [{"nombre": "Reforma al mercado de capitales (MK4)", "resumen": "Despachada a ley."},
          {"nombre": "Reajuste del sector público", "resumen": "Sueldos y aguinaldos."}]
    pedidos = _base(monkeypatch, [[1, .2], [.2, 1]],
                    [json.dumps({"0": "ley_similar"}),
                     json.dumps({"nombre": "Reajuste de sueldos públicos y reforma MK4 despachados", "resumen": "R."})])
    reg = []
    salida = marcos.unir_repetidas(ns, reg)
    assert len(salida) == 1 and salida[0]["nombre"] == "Reajuste de sueldos públicos y reforma MK4 despachados"
    assert len(pedidos) == 2 and reg[-1]["por"] == "nombre de la unión de leyes"


def test_si_no_hay_nombre_nuevo_queda_anotado(monkeypatch):
    ns = [{"nombre": "Reforma MK4"}, {"nombre": "Reajuste del sector público"}]
    _base(monkeypatch, [[1, .2], [.2, 1]], [json.dumps({"0": "ley_similar"}), "no sé"])
    reg = []
    salida = marcos.unir_repetidas(ns, reg)
    assert len(salida) == 1 and "sin nombre nuevo" in reg[-1]["por"]


def test_equipo_une_leyes_y_pide_nombre(monkeypatch):
    ns = [{"nombre": "Reforma al mercado de capitales (MK4) despachada a ley"},
          {"nombre": "Reajuste del sector público aprobado por el Congreso"}]
    pedidos = _base(monkeypatch, [[1, .05], [.05, 1]], [json.dumps({"nombre": "Leyes", "resumen": ""})])
    monkeypatch.setattr(marcos, "correcciones", lambda: {"criterios": [], "ejemplos": [], "no_unir": [], "unir": [
        {"a": "Reforma al mercado de capitales (MK4) despachada a ley",
         "b": "Reajuste del sector público aprobado por el Congreso", "renombrar": True}]})
    salida = marcos.unir_repetidas(ns, [])
    assert len(salida) == 1 and salida[0]["nombre"] == "Leyes" and len(pedidos) == 1


def test_las_ya_revisadas_no_se_vuelven_a_preguntar(monkeypatch):
    ns = [{"nombre": "Bono por hijo"}, {"nombre": "Reajuste"}, {"nombre": "Encuesta Cadem"}]
    S = [[1, .3, 0], [.3, 1, .2], [0, .2, 1]]
    pedidos = _base(monkeypatch, S, [json.dumps({"0": "distinto"})])
    reg = []
    marcos.unir_repetidas(ns, reg, distintas=2)
    assert len(pedidos) == 1 and "Bono por hijo" not in pedidos[0][1]  # solo el par nuevo (Reajuste, Encuesta)
    assert len(reg) == 1


def test_completar_suma_solo_a_las_que_quedaron(monkeypatch):
    a = lambda t: {"fuente": t, "titulo": t, "enlace": t}
    top = [{"nombre": "Crisis del Mapocho", "articulos": [a("1")]}, {"nombre": "Ola de calor", "articulos": [a("2")]}]
    nuevos = [{"articulos": [a("agricultores")]}, {"articulos": [a("golpe de calor")]}, {"articulos": [a("otra cosa")]}]
    S = [[1, 0, .3, 0, .2], [0, 1, 0, .3, 0], [.3, 0, 1, .4, 0], [0, .3, .4, 1, 0], [.2, 0, 0, 0, 1]]
    pedidos = _base(monkeypatch, S, [json.dumps({"0": "efecto", "1": "distinto", "2": "prevencion"})])
    reg = []
    salida = marcos.unir_repetidas(top + nuevos, reg, distintas=2, solo_sumar=True)
    assert len(salida) == 2  # el grupo que no se sumó no queda como narrativa nueva
    assert sorted(s["nombre"] for s in salida) == ["Crisis del Mapocho + (grupo)", "Ola de calor + (grupo)"]
    assert pedidos[0][1].count("A) ") == 3  # no se compararon los grupos nuevos entre sí ni las ya revisadas
    assert "(grupo sin nombre)" in pedidos[0][1]


def test_juntar_deja_el_nombre_de_la_que_tiene_nombre():
    a = lambda f: {"fuente": f, "titulo": f, "enlace": f}
    chica = {"nombre": "Ola de calor", "articulos": [a("x")]}
    grande = {"articulos": [a(str(k)) for k in range(5)]}
    assert marcos._juntar([grande, chica])["nombre"] == "Ola de calor"


def test_cupos_por_bloque():
    cfg = {"temas_arriba": ["medio_ambiente", "energia_mineria"], "max_narrativas": 4,
           "max_narrativas_bloque": {"arriba": 2, "otros": 2}}
    arriba, cupos = seleccion.bloques(cfg)
    a = lambda f: {"fuente": f}
    n = lambda tema, k: {"tema": tema, "articulos": [a(str(i)) for i in range(k)]}
    top = [n("economia", 30), n("salud", 25), n("internacional", 20), n("medio_ambiente", 5), n("energia_mineria", 4),
           n("medio_ambiente", 3)]
    salida = seleccion._cortar(top, cupos, arriba)
    # las ambientales chicas no compiten por tamaño con las de otros temas
    assert [x["tema"] for x in salida] == ["economia", "salud", "medio_ambiente", "energia_mineria"]


def test_sin_bloques_es_como_antes():
    cfg = {"max_narrativas": 2}
    arriba, cupos = seleccion.bloques(cfg)
    top = [{"tema": "economia"}, {"tema": "salud"}, {"tema": "medio_ambiente"}]
    assert seleccion._cortar(top, cupos, arriba) == top[:2]


def test_candidatas_por_bloque():
    cfg = {"narrativas_tope_tema": {"medio_ambiente": 9}, "narrativas_tope": 3}
    a = lambda f: {"fuente": f}
    n = lambda tema, k: {"tema": tema, "articulos": [a(str(i)) for i in range(k)]}
    pool = [n("economia", 50)] * 5 + [n("medio_ambiente", 4)] * 5
    c = seleccion._candidatas(pool, {"arriba": 4, "otros": 2}, cfg, {"medio_ambiente"})
    assert sum(x["tema"] == "medio_ambiente" for x in c) == 4 and sum(x["tema"] == "economia" for x in c) == 2


def test_casos_reciben_los_criterios_del_equipo(monkeypatch, tmp_path):
    monkeypatch.setattr(marcos, "DATOS", tmp_path)
    monkeypatch.setattr(marcos, "correcciones", lambda: {"criterios_caso": ["La caída de aprobación va en el caso."]})
    pedidos = []
    monkeypatch.setattr(marcos, "preguntar_claude", lambda t, prompt, *a: pedidos.append(prompt) or "{}")
    marcos.asignar_casos([{"nombre": "Crisis del Mapocho"}, {"nombre": "Caída de la aprobación de Kast"}], object())
    assert pedidos and "La caída de aprobación va en el caso." in pedidos[0]


def test_tema_del_equipo_manda_sobre_la_narrativa(monkeypatch):
    monkeypatch.setattr(marcos, "correcciones", lambda: {"ejemplos": [
        {"narrativa": "Renuncia de Cristián Muga en ENAP", "decision": "tema:probidad_justicia"}]})
    assert marcos.tema_del_equipo("Renuncia de Muga a directorio de ENAP") == "probidad_justicia"
    assert marcos.tema_del_equipo("Imputación del CEO de Anglo American") is None


def test_uniones_reciben_reglas_y_fuentes(monkeypatch):
    a = lambda f: {"fuente": f, "titulo": f, "enlace": f}
    ns = [{"nombre": "Avisos de altas temperaturas", "articulos": [a("x"), a("y")]},
          {"nombre": "Incendio de pastizales en Rancagua", "articulos": [a("z")]}]
    pedidos = _base(monkeypatch, [[1, .2], [.2, 1]], [json.dumps({"0": "distinto"})])
    monkeypatch.setattr(marcos, "correcciones", lambda: {"criterios": [], "ejemplos": [], "no_unir": [], "unir": [],
                                                         "criterios_union": ["Calor e incendios son distintos."]})
    marcos.unir_repetidas(ns, [])
    assert "Calor e incendios son distintos." in pedidos[0][1] and "(2 fuentes)" in pedidos[0][1]


def test_tema_secundario_y_del_equipo(monkeypatch):
    from afluentes import agenda
    arts = [{"tema": "economia"}] * 6 + [{"tema": "energia_mineria"}] * 3 + [{"tema": "otros"}]
    assert agenda.tema_secundario(arts, "economia") == "energia_mineria"
    assert agenda.tema_secundario(arts[:9] + [{"tema": "salud"}], "economia") == "energia_mineria"
    assert agenda.tema_secundario([{"tema": "economia"}] * 9 + [{"tema": "salud"}], "economia") == ""
    monkeypatch.setattr(marcos, "correcciones", lambda: {"ejemplos": [
        {"narrativa": "Subsidio Eléctrico 2027: postulaciones y montos", "decision": "tema:economia+energia_mineria"}]})
    assert marcos.temas_del_equipo("Subsidio Eléctrico 2027: postulaciones y montos") == ("economia", "energia_mineria")
    assert marcos.tema_del_equipo("Subsidio Eléctrico 2027: postulaciones y montos") == "economia"


def test_trabajo_se_lee_como_economia():
    from afluentes import agenda
    assert agenda._leer_guardado({"t": "trabajo_pensiones", "d": False, "v": 6})[0] == "economia"
    assert agenda._leer_guardado("trabajo_pensiones")[0] == "economia"
