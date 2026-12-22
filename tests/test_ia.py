import json
import types

from afluentes import agenda, comun


class _Fake:
    def __init__(self, texto):
        self.texto = texto
        self.messages = self

    def create(self, **kw):
        assert kw["thinking"] == {"type": "disabled"}
        bloques = [types.SimpleNamespace(type="thinking", thinking="..."), types.SimpleNamespace(type="text", text=self.texto)]
        return types.SimpleNamespace(content=bloques, usage=types.SimpleNamespace(input_tokens=10, output_tokens=5))


def test_preguntar_claude_ignora_razonamiento():
    comun.USO_IA.clear()
    assert comun.preguntar_claude("prueba", "hola", 50, _Fake("ok")) == "ok"
    assert comun.USO_IA["prueba"] == {"llamadas": 1, "entrada": 10, "salida": 5}


def test_agenda_con_ia(monkeypatch):
    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda: _Fake(json.dumps({"0": "seguridad", "1": "inventado"})))
    lote = [{"titulo": "Detienen banda en Antofagasta"}, {"titulo": "Sequía en Petorca deja sin agua potable"}]
    # un tema inválido cae a palabras clave y queda marcado con duda
    assert agenda._con_claude(lote) == [("seguridad", False), ("medio_ambiente", True)]


def test_agenda_sigue_tras_un_lote_malo(monkeypatch):
    import anthropic
    respuestas = iter(["{malo", "{malo", json.dumps({str(i): "seguridad" for i in range(2)})])
    monkeypatch.setattr(anthropic, "Anthropic", lambda: _Fake(next(respuestas)))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setattr(agenda, "ajustes", lambda: {"modelo_ia": "m", "agenda_lote_ia": 1, "agenda_max_lotes_ia": 5})
    monkeypatch.setattr(agenda, "leer_json", lambda *a, **k: {})
    monkeypatch.setattr(agenda, "escribir_json", lambda *a, **k: None)
    arts = [{"titulo": "Uno", "fecha": "2026-12-15", "enlace": "a", "fuente": "f"},
            {"titulo": "Dos", "fecha": "2026-12-14", "enlace": "b", "fuente": "f"}]
    agenda.clasificar(arts)
    assert [a["tema_por"] for a in arts] == ["palabras", "ia"]  # el primer lote falló dos veces; el segundo siguió


def test_agenda_duda(monkeypatch):
    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda: _Fake(json.dumps({"0": "salud?"})))
    assert agenda._con_claude([{"titulo": "Algo raro"}]) == [("salud", True)]


def test_lectura_reintenta_json_mal_formado(monkeypatch):
    from afluentes import lectura
    buena = {"puntos": ["Economía es el tema con más peso."],
             "secciones": {s: "Texto." for s in lectura.SECCIONES}}
    respuestas = iter(['{"puntos": ["roto" "sin dos puntos"]}', json.dumps(buena, ensure_ascii=False)])
    monkeypatch.setattr(lectura, "preguntar_claude", lambda *a, **k: next(respuestas))
    monkeypatch.setattr(lectura, "_datos_para_ia", lambda d: {})
    monkeypatch.setattr(lectura, "resumen_temas", lambda d: [])
    monkeypatch.setattr(lectura, "ajustes", lambda: {})
    res = lectura.con_claude({})
    assert res["por"] == "ia" and len(res["analisis"]) == 6


def test_lectura_rehace_porcentaje_invertido(monkeypatch):
    from afluentes import lectura
    secs = {s: "Texto." for s in lectura.SECCIONES}
    mala = {"puntos": ["Medio ambiente tiene 58,5 % de su publicación en el nicho ambientalista."], "secciones": secs}
    buena = {"puntos": ["El ambientalismo dedica 58,5 % de lo que publica a medio ambiente."], "secciones": secs}
    respuestas = iter([json.dumps(mala, ensure_ascii=False), json.dumps(buena, ensure_ascii=False)])
    pedidos = []
    monkeypatch.setattr(lectura, "preguntar_claude", lambda t, prompt, *a, **k: pedidos.append(prompt) or next(respuestas))
    monkeypatch.setattr(lectura, "_datos_para_ia", lambda d: {"x": 58.5})
    monkeypatch.setattr(lectura, "resumen_temas", lambda d: [])
    monkeypatch.setattr(lectura, "ajustes", lambda: {})
    res = lectura.con_claude({})
    assert "dedica 58,5 %" in res["puntos"][0]
    assert "al revés" in pedidos[1]


def test_decidir_corrige_contradicciones_de_la_ia():
    from afluentes.marcos import decidir
    todos = set(range(40))
    # «coherente» pero con todo marcado como ajeno: se ignoran las marcas
    assert decidir(True, todos, 40, "Cambio de gabinete") == (True, set(), decidir(True, todos, 40, "x")[2])
    # «mezcla» pero sus propias marcas dicen que 31 de 38 son la misma noticia
    coh, fuera, _ = decidir(False, set(range(7)), 38, "Ley de 40 horas")
    assert coh and fuera == set(range(7))
    # mezcla de verdad
    assert decidir(False, set(range(23)), 31, "Prisión preventiva")[0] is False
    # sin nombre no se publica
    assert decidir(False, set(), 40, "")[0] is False


def test_temperatura_cero_y_respaldo_si_el_modelo_no_la_acepta(monkeypatch):
    comun._SIN_TEMPERATURA = False
    llamadas = []

    class Exigente(_Fake):
        def create(self, **kw):
            llamadas.append(kw.get("temperature"))
            if "temperature" in kw:
                raise ValueError("temperature is not supported for this model")
            return super().create(**kw)

    assert comun.preguntar_claude("agenda", "hola", 50, Exigente("ok")) == "ok"
    assert llamadas == [0.0, None]
    comun._SIN_TEMPERATURA = False
    llamadas.clear()
    comun.preguntar_claude("lectura", "hola", 50, _Fake("ok"))


def test_extraer_json_tolera_texto_extra():
    assert comun.extraer_json('Aquí va: [[0, 4]]\n\n[[1, 2]] nota', "[") == [[0, 4]]
    assert comun.extraer_json('{"a": 1} y algo más {"b": 2}') == {"a": 1}


def test_criterios_del_equipo_y_ruido(monkeypatch):
    import json
    from afluentes import marcos
    arts = [{"fuente": f"F{i}", "nicho": "farandula", "titulo": f"Reality: final del programa {i}", "enlace": str(i)} for i in range(6)]
    n = {"id": "x", "articulos": arts, "palabras": ["reality"]}
    pedidos = []
    resp = {"coherente": True, "fuera": [], "nombre": "Final del reality", "busqueda": "reality", "marco": "humor",
            "resumen": "Termina el reality.", "ruido": "deporte_farandula"}
    monkeypatch.setattr(marcos, "preguntar_claude", lambda t, p, *a: pedidos.append(p) or json.dumps(resp))
    res = marcos._con_claude(object(), "m", n)
    assert not res["coherente"] and "farándula" in res["_motivo"]
    assert "Criterios del equipo" in pedidos[0] and "Angélica Sepúlveda" in pedidos[0]  # ejemplos de correcciones_ia.yaml
    assert "[Farándula" in pedidos[0] or "[farandula" in pedidos[0].lower()


def test_orden_por_bloque_y_volumen():
    from afluentes import metricas
    ns = [{"tema": "economia", "intensidad": 900}, {"tema": "medio_ambiente", "intensidad": 50},
          {"tema": "energia_mineria", "intensidad": 300}, {"tema": "seguridad", "intensidad": 1200}]
    metricas.ordenar(ns, {"temas_arriba": ["medio_ambiente", "energia_mineria"]})
    assert [x["tema"] for x in ns] == ["energia_mineria", "medio_ambiente", "seguridad", "economia"]
    assert [x["bloque"] for x in ns] == ["arriba", "arriba", "otros", "otros"]


def test_version_4_solo_rehace_economia_y_trabajo():
    from afluentes import agenda
    assert agenda._vieja("economia", 3) and agenda._vieja("trabajo_pensiones", 3)
    assert not agenda._vieja("seguridad", 3) and agenda._vieja("seguridad", 2)
    assert not agenda._vieja("economia", 4)
    assert "IFE para cesantes" in agenda._prompt_temas([{"titulo": "x"}])


def test_ruido_solo_acepta_valores_fijos(monkeypatch):
    import json
    from afluentes import marcos
    arts = [{"fuente": f"F{i}", "nicho": "economia", "titulo": f"Senado rechaza el IFE para cesantes {i}", "enlace": str(i)} for i in range(6)]
    n = {"id": "y", "articulos": arts, "palabras": ["ife"]}
    resp = {"coherente": True, "fuera": [5], "nombre": "Rechazo al IFE", "busqueda": "IFE", "marco": "economia",
            "resumen": "El Senado rechazó el IFE.", "ruido": "El titular 5 trata de otra cosa."}
    monkeypatch.setattr(marcos, "preguntar_claude", lambda *a: json.dumps(resp))
    assert marcos._con_claude(object(), "m", n)["coherente"]
