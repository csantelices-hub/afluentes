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
