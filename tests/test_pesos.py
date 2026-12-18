from afluentes import agenda


def test_raiz_reduce_peso_de_medio_prolifico(monkeypatch):
    monkeypatch.setattr(agenda, "ajustes", lambda: {"peso_fuente": "raiz"})
    arts = [{"fuente": "Grande", "nicho": "derecha", "tema": "salud"} for _ in range(100)]
    arts += [{"fuente": f"Chica{i}", "nicho": "derecha", "tema": "economia"} for i in range(10)]
    cuenta, total = agenda._pesos(arts)
    # plano: salud 100/110; raíz: 10 contra 10
    assert abs(cuenta["derecha"]["salud"] / total["derecha"] - 0.5) < 1e-9


def test_tope_por_fuente():
    from afluentes.agenda import _escala_tope
    aporte = {("derecha", "Grande"): 60.0, **{("derecha", f"F{i}"): 5.0 for i in range(8)}}
    esc = _escala_tope(aporte, 0.15)
    pesos = {k: w * esc[k] for k, w in aporte.items()}
    total = sum(pesos.values())
    assert abs(pesos[("derecha", "Grande")] / total - 0.15) < 0.01   # la fuente grande queda en 15 %
    assert esc[("derecha", "F0")] == 1.0                                # las chicas no se tocan
    # Con 3 fuentes nadie puede bajar de un tercio: el tope sube a 1/3
    esc3 = _escala_tope({("x", "a"): 10.0, ("x", "b"): 1.0, ("x", "c"): 1.0}, 0.15)
    p = {"a": 10 * esc3[("x", "a")], "b": 1.0, "c": 1.0}
    assert abs(p["a"] / sum(p.values()) - 1 / 3) < 0.01
