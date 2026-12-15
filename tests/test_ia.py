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
    assert agenda._con_claude(lote) == ["seguridad", "medio_ambiente"]  # un tema inválido cae a palabras clave
