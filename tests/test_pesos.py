from afluentes import agenda


def test_raiz_reduce_peso_de_medio_prolifico(monkeypatch):
    monkeypatch.setattr(agenda, "ajustes", lambda: {"peso_fuente": "raiz"})
    arts = [{"fuente": "Grande", "nicho": "derecha", "tema": "salud"} for _ in range(100)]
    arts += [{"fuente": f"Chica{i}", "nicho": "derecha", "tema": "economia"} for i in range(10)]
    cuenta, total = agenda._pesos(arts)
    # plano: salud 100/110; raíz: 10 contra 10
    assert abs(cuenta["derecha"]["salud"] / total["derecha"] - 0.5) < 1e-9
