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
