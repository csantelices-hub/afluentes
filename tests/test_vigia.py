"""Lo muy hablado no puede quedar fuera en silencio (vigía), ni los medios grandes llegar a medias (31-dic-2026)."""
import datetime as dt
import random
import re

from afluentes import marcos, narrativas, recolectar_medios as rm, seleccion, vigia

HOY = dt.date(2026, 12, 25)
CFG = vigia.BASE


def _art(fuente, titulo, dia=0, tema="economia"):
    return {"fuente": fuente, "titulo": titulo, "fecha": (HOY - dt.timedelta(days=dia)).isoformat(), "tema": tema,
            "enlace": f"{fuente}|{titulo}", "canal": "google", "nicho": "medios"}


def _relleno():
    r, lugares = random.Random(1), "plaza museo escuela hospital estadio mercado parque teatro camino muelle".split()
    return [_art(f"m{i % 40}", f"Vecinos visitan {r.choice(lugares)} con {r.choice(lugares)} renovado numero {i}", d)
            for d in range(13) for i in range(40)]


def _bencinas(n=20):
    formas = ["Bencinas suben hasta $33 por litro esta semana", "ENAP informa alza en el precio de la bencina",
              "Golpe al bolsillo: precio de bencinas vuelve a subir", "Nueva alza de bencinas según ENAP"]
    return [_art(f"m{i}", f"{formas[i % 4]} ({i})") for i in range(n)]


def _uno(_):
    return "otros"


def test_encuentra_la_noticia_que_cada_medio_titula_distinto():
    h = vigia.omitidos(_relleno() + _bencinas(), [{"nombre": "Contaminación del río Mapocho", "articulos": []}], HOY,
                       {"otros": 17}, _uno, CFG)
    assert len(h) == 1 and h[0]["terminos"][0] == "bencina" and h[0]["medios"] == 20


def test_suma_a_los_que_dicen_lo_mismo_con_otra_palabra():
    otras = [_art(f"n{i}", f"ENAP: nueva alza en el precio por litro de las gasolinas ({i})") for i in range(4)]
    h = vigia.omitidos(_relleno() + _bencinas() + otras, [{"nombre": "Otra", "articulos": []}], HOY, {"otros": 17}, _uno, CFG)
    assert h[0]["medios"] == 24


def test_lo_que_se_hablo_poco_se_omite_a_proposito():
    assert vigia.omitidos(_relleno() + _bencinas(12), [{"nombre": "Otra"}], HOY, {"otros": 0}, _uno, CFG) == []
    # y tampoco se rescata algo más chico que la narrativa más chica que se muestra
    assert vigia.omitidos(_relleno() + _bencinas(20), [{"nombre": "Otra"}], HOY, {"otros": 25}, _uno, CFG) == []


def test_no_avisa_de_lo_que_ya_se_muestra():
    b = _bencinas()
    assert vigia.omitidos(_relleno() + b, [{"nombre": "Alza", "articulos": b[:10]}], HOY, {"otros": 0}, _uno, CFG) == []
    assert vigia.omitidos(_relleno() + b, [{"nombre": "Alza del precio de las bencinas"}], HOY, {"otros": 0}, _uno, CFG) == []


def test_lo_que_se_habla_siempre_no_es_nuevo():
    siempre = [_art(f"m{i}", f"ENAP informa alza en el precio de la bencina ({i}) {d}", d) for d in range(13) for i in range(20)]
    assert vigia.omitidos(_relleno() + siempre, [{"nombre": "Otra"}], HOY, {"otros": 0}, _uno, CFG) == []


def test_una_palabra_que_junta_cosas_distintas_no_es_un_hecho():
    cosas = "tributaria escolar previsional electoral procesal agraria municipal sindical portuaria sanitaria".split()
    sueltas = [_art(f"m{i}", f"Reforma {cosas[i % 10]} {cosas[(i * 3 + 1) % 10]}x{i}") for i in range(20)]
    assert vigia.omitidos(_relleno() + sueltas, [{"nombre": "Otra"}], HOY, {"otros": 0}, _uno, CFG) == []


def _elegir(monkeypatch, descarta=False, grandes=0, cupo=8, falla=False):
    def clasificar(ns):
        for n in ns:
            n["nombre"] = n.get("nombre") or n["central"]
            n["descartar"], n["fallo_ia"] = descarta or falla, falla
        return {"ia": len(ns), "detalle": [{"id": n["id"]} for n in ns], "sobrantes": []}
    monkeypatch.setattr(marcos, "clasificar", clasificar)
    monkeypatch.setattr(marcos, "unir_repetidas", lambda ns, reg, distintas=0: ns)
    monkeypatch.setattr(narrativas, "semana_anterior", lambda *a, **k: None)
    top = [{"id": f"g{k}", "nombre": f"Hecho grande {k}", "tema": "salud",
            "articulos": [_art(f"m{i}", f"Hecho grande {k} en {i}", tema="salud") for i in range(30)]} for k in range(grandes)]
    top = top or [{"id": "g", "nombre": "Hecho grande", "tema": "salud", "articulos": [_art("m1", "Hecho grande", tema="salud")]}]
    arts = _relleno() + _bencinas()
    return seleccion._con_vigia(top, list(top), len(top), arts, [], HOY, {}, {"arriba": 12, "otros": cupo}, {"medio_ambiente"}, {}, [])


def test_lo_rescatado_entra_y_se_anota(monkeypatch):
    top, _, informe = _elegir(monkeypatch)
    assert any(n.get("del_vigia") for n in top)
    assert [i["motivo"] for i in informe] == ["rescatada"] and informe[0]["medios"] == 20


def test_el_informe_nunca_guarda_texto_de_instagram():
    ig = [_art(f"m{i}", "Secreto alza precio bencina ENAP litro") | {"canal": "instagram"} for i in range(3)]
    h = {"medios": 20, "tema": "economia", "terminos": ["bencina"], "propias": ["precio", "alza", "enap", "litro"], "central": ig[0]["titulo"]}
    assert vigia.resumen(h | {"articulos": ig + _bencinas(2)}, "x")["hecho"].startswith(("Bencinas", "ENAP"))
    assert vigia.resumen(h | {"articulos": ig}, "x")["hecho"] == ""


def test_si_la_noticia_ya_esta_se_suma_y_no_sale_dos_veces(monkeypatch):
    # El desempleo del 31-dic-2026: la narrativa existía con otras publicaciones y el vigía la rescató aparte.
    propias = [_art(f"z{i}", f"Precio de la gasolina ENAP: hogares reclaman ({i})") for i in range(6)]
    n = {"id": "x", "nombre": "Reclamos de hogares", "tema": "economia", "articulos": list(propias)}
    monkeypatch.setattr(marcos, "clasificar", lambda ns: 1 / 0)  # no debe pedirle nada a la IA
    monkeypatch.setattr(narrativas, "semana_anterior", lambda *a, **k: None)
    top, _, informe = seleccion._con_vigia([n], [n], 1, _relleno() + _bencinas(), [], HOY, {}, {"arriba": 12, "otros": 8},
                                           {"medio_ambiente"}, {}, [])
    assert len(top) == 1 and len({a["fuente"] for a in top[0]["articulos"]}) == 26
    assert informe[0]["motivo"].startswith("sumada a «Reclamos de hogares»")


def test_si_la_ia_lo_descarta_queda_anotado(monkeypatch):
    top, _, informe = _elegir(monkeypatch, descarta=True)
    assert not any(n.get("del_vigia") for n in top) and "mezcla" in informe[0]["motivo"]


def test_si_la_ia_falla_no_se_anota_como_mezcla(monkeypatch):
    _, _, informe = _elegir(monkeypatch, falla=True)
    assert "falló" in informe[0]["motivo"] and "mezcla" not in informe[0]["motivo"]


def test_no_desplaza_a_noticias_mas_habladas(monkeypatch):
    top, _, informe = _elegir(monkeypatch, grandes=3, cupo=3)
    assert len(top) == 3 and not any(n.get("del_vigia") for n in top) and informe == []


# --- Medios grandes: Google corta en ~100 resultados por consulta ---

AHORA = dt.datetime(2026, 12, 25, 18, tzinfo=dt.timezone.utc)
PAL = ("incendio juicio alcalde ruta hospital fútbol dólar lluvia escuela robo puerto senado festival huelga vacuna "
       "minería vivienda cobre elección turismo").split()


def _google_falso(por_dia, tope=100):
    r = random.Random(3)
    notas = [(k * 24 / por_dia, f"{' '.join(r.sample(PAL, 3))} nota {k}") for k in range(4 * por_dia)]  # (horas atrás, titular)
    orden = notas[:]
    r.shuffle(orden)  # Google no ordena por fecha

    def consulta(q):
        s = orden
        if (m := re.search(r"when:(\d+)([dh])", q)):
            s = [n for n in s if n[0] < int(m[1]) * (24 if m[2] == "d" else 1)]
        for p in re.findall(r'"([^"]+)"', q):
            s = [n for n in s if p in n[1]]
        consulta.pedidas.append(q)
        return [{"titulo": t, "enlace": t, "fecha": (AHORA - dt.timedelta(hours=h)).date().isoformat()} for h, t in s[:tope]]
    consulta.pedidas = []
    consulta.notas = notas
    return consulta


def _preparar(monkeypatch, por_dia, nicho="medios"):
    g = _google_falso(por_dia)
    monkeypatch.setattr(rm, "_google_consulta", g)
    monkeypatch.setattr(rm, "hoy", lambda: HOY)
    monkeypatch.setattr(rm.time, "sleep", lambda s: None)
    monkeypatch.setattr(rm, "fuentes_web", lambda: [(nicho, {"nombre": "Medio", "dominio": "medio.cl"})])
    rm.EN_TOPE.clear()
    rm.GRANDES.clear()
    return g


def _hace(horas):
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=horas)).isoformat()


def test_medio_chico_se_lee_con_una_sola_consulta(monkeypatch):
    g = _preparar(monkeypatch, 30)
    assert len(rm.google_noticias("medio.cl")) == 60 and len(g.pedidas) == 1 and not rm.GRANDES


def test_medio_grande_sin_tandas_se_completa_por_palabras(monkeypatch):
    g = _preparar(monkeypatch, 116)
    hay = {i["titulo"] for i in rm.google_noticias("medio.cl")}
    assert len(hay) >= 0.9 * 232 and len(g.pedidas) <= 17
    assert rm.GRANDES["medio.cl"]["llena"] == HOY.isoformat() and rm.GRANDES["medio.cl"]["leido"]


def test_con_tandas_al_dia_basta_una_consulta_mas(monkeypatch):
    g = _preparar(monkeypatch, 116)
    rm.GRANDES["medio.cl"] = {"llena": HOY.isoformat(), "leido": _hace(4)}
    hay = {i["titulo"] for i in rm.google_noticias("medio.cl")}
    assert len(g.pedidas) == 2 and "when:7h" in g.pedidas[1]
    assert {t for h, t in g.notas if h < 4} <= hay


def test_el_futbol_se_lee_como_antes(monkeypatch):
    g = _preparar(monkeypatch, 116, nicho="futbol")
    rm.google_noticias("medio.cl")
    assert len(g.pedidas) == 3 and not rm.GRANDES


def test_las_tandas_leen_solo_los_grandes_desde_la_ultima_vez(tmp_path, monkeypatch):
    g = _preparar(monkeypatch, 116)
    guardado, estado = [], {"medio.cl": {"llena": HOY.isoformat(), "leido": _hace(3)}, "viejo.cl": {"llena": "2026-11-01"}}
    monkeypatch.setattr(rm, "fuentes_web", lambda: [("medios", {"nombre": n, "dominio": d}) for n, d in
                                                    (("Medio", "medio.cl"), ("Viejo", "viejo.cl"), ("Chico", "chico.cl"))])
    monkeypatch.setattr(rm, "leer_json", lambda r, d=None: estado)
    monkeypatch.setattr(rm, "escribir_json", lambda r, d: None)
    monkeypatch.setattr(rm, "guardar_descartados", lambda: None)
    monkeypatch.setattr(rm, "es_ruido", lambda a: False)
    monkeypatch.setattr(rm, "guardar", lambda x: guardado.extend(x) or len(x))
    assert rm.leer_grandes() == len(guardado) > 0
    assert [q for q in g.pedidas] == ["site:medio.cl when:6h"] and {a["fuente"] for a in guardado} == {"Medio"}


def test_un_medio_enorme_queda_anotado_como_incompleto(monkeypatch):
    _preparar(monkeypatch, 3000)
    rm.google_noticias("medio.cl")
    assert "medio.cl" in rm.EN_TOPE


def test_cobertura_no_se_salta_en_silencio_lo_que_no_puede_medir(tmp_path, monkeypatch):
    from afluentes import sitio_propio
    guardado = {}
    notas = [{"fuente": f, "canal": "google", "fecha": HOY.isoformat(), "titulo": f"{f} nota {i}"} for f in ("Detenido", "Sin feed", "Caído", "Bien") for i in range(9)]
    monkeypatch.setattr(rm, "hoy", lambda: HOY)
    monkeypatch.setattr(rm, "DATOS", tmp_path)
    monkeypatch.setattr(rm, "leer_jsonl", lambda r: notas if HOY.isoformat() in str(r) else [])
    monkeypatch.setattr(rm, "fuentes_web", lambda: [("m", {"nombre": f, "dominio": f}) for f in ("Detenido", "Sin feed", "Caído", "Bien")])
    monkeypatch.setattr(rm, "leer_json", lambda r, d=None: {k: {"feed": k} for k in ("Detenido", "Caído", "Bien")})
    monkeypatch.setattr(rm, "escribir_json", lambda r, d: guardado.update({r.name: d}))
    monkeypatch.setattr(rm, "es_ruido", lambda a: False)
    monkeypatch.setattr(sitio_propio, "descubrir", lambda d: {})

    def feed(url, limite):
        if url == "Caído":
            raise OSError("no responde")
        return [] if url == "Detenido" else [{"titulo": f"Bien nota {i}"} for i in range(9)]
    monkeypatch.setattr(sitio_propio, "_leer_feed", feed)
    s = rm.cobertura()
    assert [m["fuente"] for m in s["medios"]] == ["Bien"]
    assert {m["fuente"]: m["motivo"] for m in s["sin_medir"]} == {
        "Detenido": "su feed está detenido", "Sin feed": "no tiene feed conocido", "Caído": "su feed no responde"}
