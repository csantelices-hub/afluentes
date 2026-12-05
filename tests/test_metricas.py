from afluentes import metricas

CFG = {"min_fuentes_por_nicho": 2, "trasciende": {"min_nichos": 5, "min_busquedas": 40}, "confianza": {"alta": 20, "media": 8}}


def art(fuente, nicho, sec=None):
    return {"fuente": fuente, "nicho": nicho, "secundario": sec, "fecha": "2026-12-01"}


def test_nicho_requiere_dos_fuentes():
    arts = [art("A", "hogar"), art("A", "hogar"), art("B", "futbol")]
    assert metricas.alcanzados(arts, 2) == []
    assert metricas.alcanzados(arts + [art("C", "hogar")], 2) == ["hogar"]


def test_secundario_pesa_la_mitad():
    arts = [art("A", "ambientalismo", "regiones"), art("B", "ambientalismo", "regiones"), art("C", "regiones")]
    assert metricas.pesos_por_nicho(arts)["regiones"] == 2.0


def test_cuadrante_y_confianza():
    assert metricas.cuadrante(5, 40, CFG) == "trascendio"
    assert metricas.cuadrante(5, 10, CFG) == "conversa"
    assert metricas.cuadrante(1, 80, CFG) == "busca"
    assert metricas.cuadrante(1, None, CFG) == "burbuja"
    assert metricas.confianza(20, CFG) == "Alta" and metricas.confianza(8, CFG) == "Media" and metricas.confianza(7, CFG) == "Baja"
