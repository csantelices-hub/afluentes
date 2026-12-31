"""Ensayo de los arreglos del 31-dic-2026 con Google y la IA reales. Solo lee y muestra: no guarda, no publica.

    python herramientas/ensayo_arreglos.py google      # ¿cuánto más llega de los medios grandes?
    python herramientas/ensayo_arreglos.py ia FECHA…   # ¿qué haría el vigía con la revisión de la IA?

El registro de GitHub es público: nunca se imprime texto de Instagram.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from afluentes import agenda, marcos, narrativas, recolectar_medios as rm, seleccion, sitio_propio  # noqa: E402
from afluentes.comun import DATOS, USO_IA, ajustes, articulos_recientes, hoy, leer_jsonl, normalizar  # noqa: E402


def _palabras(t):
    return {p for p in re.findall(r"[a-z0-9ñ]+", normalizar(t)) if len(p) > 3}


def _portada_bio_bio() -> dict[str, str]:
    """Notas de Bío-Bío de ayer y hoy, tomadas de su propio sitio (portada y secciones): titular según su dirección."""
    base, dias = "https://www.biobiochile.cl", {(hoy() - dt.timedelta(days=i)).strftime("%Y/%m/%d") for i in (0, 1)}
    notas, vistas, cola = {}, set(), [base + "/"]
    while cola and len(vistas) < 25:
        url = cola.pop(0)
        if url in vistas:
            continue
        vistas.add(url)
        try:
            t = sitio_propio._get(url).text
        except Exception as exc:
            print("  no se pudo leer", url, type(exc).__name__)
            continue
        for enlace, dia, slug in re.findall(r"((?:https://www\.biobiochile\.cl)?/noticias/[^\"' ]*?/(\d{4}/\d\d/\d\d)/([a-z0-9-]+)\.shtml)", t):
            if dia in dias:
                notas[slug] = dia
        for lista in re.findall(r"(?:https://www\.biobiochile\.cl)?(/lista/categorias/[a-z0-9-/]+)", t):
            if base + lista not in vistas:
                cola.append(base + lista)
        time.sleep(1)
    print(f"Sitio de Bío-Bío: {len(vistas)} páginas leídas, {len(notas)} notas de ayer y hoy")
    return notas


def ensayo_google() -> None:
    conteo = Counter()
    for i in range(1, 4):
        for a in leer_jsonl(DATOS / "articulos" / f"{(hoy() - dt.timedelta(days=i)).isoformat()}.jsonl"):
            if a.get("canal") == "google":
                conteo[a["fuente"]] += 1
    por_nombre = {f["nombre"]: f for _, f in rm.fuentes_web() if f.get("dominio")}
    original, pedidos = rm._google_consulta, []

    def espia(q):
        r = original(q)
        pedidos.append((q, [i["titulo"] for i in r]))
        return r
    rm._google_consulta = espia
    rm.EN_TOPE.clear()
    print(f"{'medio':30} antes ahora consultas segundos")
    total = [0, 0, 0]
    leidos = {}
    for nombre, _ in conteo.most_common(24):
        f = por_nombre.get(nombre)
        if not f:
            continue
        pedidos.clear()
        t0 = time.time()
        try:
            ahora = rm.google_noticias(f["dominio"])
        except Exception as exc:
            print(f"{nombre[:30]:30} falló: {type(exc).__name__} {str(exc)[:80]}")
            continue
        # «antes»: la regla que está en uso (la consulta de 2 días y, si viene llena, los dos días sin partir)
        antes = set(pedidos[0][1])
        enteros = {t for q, ts in pedidos if "after:" in q and '"' not in q for t in ts}
        antes = enteros if len(enteros) > len(antes) else antes
        leidos[nombre] = (antes, {i["titulo"] for i in ahora})
        total = [total[0] + len(antes), total[1] + len(leidos[nombre][1]), total[2] + len(pedidos)]
        print(f"{nombre[:30]:30} {len(antes):5} {len(leidos[nombre][1]):5} {len(pedidos):6} {time.time() - t0:7.0f}"
              + ("  sigue lleno" if f["dominio"] in rm.EN_TOPE else ""))
        if nombre == "Radio Bío-Bío":
            for q, ts in pedidos:
                print(f"      {len(ts):4}  {q}")
            partes = [(q, set(ts)) for q, ts in pedidos if '"' in q]
            for (q1, a), (q2, b) in zip(partes[::2], partes[1::2]):
                print(f"      repetidas entre las dos partes: {len(a & b)}")
        time.sleep(1.5)
    print("TOTAL antes", total[0], "ahora", total[1], "consultas", total[2])
    if "Radio Bío-Bío" in leidos:
        notas = _portada_bio_bio()
        for k, nom in enumerate(("antes", "ahora")):
            tit = [_palabras(t) for t in leidos["Radio Bío-Bío"][k]]
            si = [s for s in notas if any(len(_palabras(s.replace("-", " ")) & t) >= 0.7 * max(1, len(_palabras(s.replace("-", " ")))) for t in tit)]
            print(f"De las {len(notas)} notas del sitio, llegan {nom}: {len(si)} ({100 * len(si) / max(1, len(notas)):.0f} %)")
            if k:
                print("  faltan, por ejemplo:", [s for s in notas if s not in si][:12])
    rm._google_consulta = original
    s = rm.cobertura(30)
    print("PRUEBA DE COBERTURA. Medidos:", [(m["fuente"], m["pct"]) for m in s["medios"]])
    print("Sin medir:", [(m["fuente"], m["motivo"]) for m in s["sin_medir"]])


def _crudo(q):
    """Títulos con su hora de publicación, sin pasar por los filtros."""
    import urllib.parse
    cfg = ajustes()
    f = rm._feed(rm.URL_GN.format(q=urllib.parse.quote(q), hl=cfg["idioma"], gl=cfg["pais"], lang=cfg["idioma"].split("-")[0]), esperas_429=2)
    time.sleep(1)
    return {re.sub(r"\s+-\s+[^-]+$", "", e.get("title", "")): e.get("published_parsed") for e in f.entries}


def _secciones(dominio, cuantas=14):
    """Secciones del sitio según los enlaces de su portada: los comienzos de dirección más repetidos."""
    import urllib.parse
    t = sitio_propio._get(f"https://www.{dominio}/").text
    c = Counter()
    for h in set(re.findall(r'href="([^"#?]+)', t)):
        u = urllib.parse.urlparse(urllib.parse.urljoin(f"https://www.{dominio}/", h))
        if not u.netloc.endswith(dominio):
            continue
        partes = [x for x in u.path.split("/") if x][:-1]
        partes = partes[:next((i for i, x in enumerate(partes) if re.fullmatch(r"\d{4}", x)), len(partes))]
        for k in range(1, min(3, len(partes)) + 1):
            c["/".join(partes[:k])] += 1
    return [s for s, k in c.most_common(60) if k >= 2 and not re.search(r"assets|static|css|js|img|wp-|tag|autor|author|lista", s)][:cuantas]


COMUNES = set("para tras chile como esta este desde sobre entre hasta anos dias region gobierno presidente kast tiene mas pero "
              "sera cuando donde quien todo todos ante bajo cada segun tambien luego mientras".split())


def ensayo_estrategias() -> None:
    ahora = time.time()
    dominios = {"Radio Bío-Bío": "biobiochile.cl", "T13": "t13.cl", "ADN Radio": "adnradio.cl", "24 Horas": "24horas.cl"}
    for nombre, dom in dominios.items():
        base = f"site:{dom} when:2d"
        dias = [f"site:{dom} after:{(hoy() - dt.timedelta(days=i + 1)).isoformat()} before:{(hoy() - dt.timedelta(days=i - 1)).isoformat()}" for i in (0, 1)]
        res, n = {}, {}
        def correr(clave, consultas):
            r, k = {}, []
            for q in consultas:
                try:
                    x = _crudo(q)
                except Exception as exc:
                    k.append(type(exc).__name__)
                    continue
                r.update(x)
                k.append(len(x))
            res[clave], n[clave] = r, k
        correr("en uso (2 días y cada día)", [base, *dias])
        correr("por horas (1, 3, 6, 12, 24)", [f"site:{dom} when:{h}h" for h in (1, 3, 6, 12, 24)])
        cuenta = Counter(p for t in res["en uso (2 días y cada día)"] for p in _palabras(t) if p not in COMUNES)
        pal = [p for p, _ in cuenta.most_common(16)]
        correr("por palabras propias (16)", [f'{base} "{p}"' for p in pal])
        try:
            sec = _secciones(dom)
        except Exception as exc:
            sec, _ = [], print("  sin secciones:", type(exc).__name__)
        correr("por secciones del sitio", [f"site:{dom}/{x} when:2d" for x in sec])
        union = {}
        for r in res.values():
            union.update(r)
        print(f"\n===== {nombre}: {len(union)} notas distintas entre todas las formas")
        print("  secciones:", list(zip(sec, n.get("por secciones del sitio", []))))
        for k, r in res.items():
            print(f"  {k:32} {len(r):4} notas ({100 * len(r) / max(1, len(union)):3.0f} %) · {len(n[k])} consultas · {n[k]}")
        for h in (1, 3, 6, 12, 24):
            rec = {t for t, f in union.items() if f and ahora - __import__("calendar").timegm(f) <= h * 3600}
            print(f"  publicadas en las últimas {h:2} h: {len(rec):3} en total")
        q6 = _crudo(f"site:{dom} when:6h")
        rec = {t for t, f in union.items() if f and ahora - __import__("calendar").timegm(f) <= 6 * 3600}
        print(f"  la consulta de 6 h trae {len(q6)} y cubre {len(rec & set(q6))} de las {len(rec)} de las últimas 6 h")
        if nombre == "Radio Bío-Bío":
            notas = _portada_bio_bio()
            combos = {**res, "en uso + secciones": {**res["en uso (2 días y cada día)"], **res["por secciones del sitio"]},
                      "en uso + secciones + palabras": {**res["en uso (2 días y cada día)"], **res["por secciones del sitio"], **res["por palabras propias (16)"]}, "todo": union}
            for k, r in combos.items():
                tit = [_palabras(t) for t in r]
                si = sum(any(len(_palabras(s.replace("-", " ")) & t) >= 0.7 * max(1, len(_palabras(s.replace("-", " ")))) for t in tit) for s in notas)
                print(f"  de las {len(notas)} notas del sitio, {k:32} {si} ({100 * si / max(1, len(notas)):.0f} %)")


def ensayo_final() -> None:
    """La recolección completa del código nuevo, sobre una copia de los datos, y después una tanda de medios grandes."""
    def foto():
        c, n = Counter(), Counter()
        for i in range(3):
            d = (hoy() - dt.timedelta(days=i)).isoformat()
            for a in leer_jsonl(DATOS / "articulos" / f"{d}.jsonl"):
                if a.get("canal") != "instagram":
                    c[d, a["fuente"]] += 1
                    n[d] += 1
        return c, n

    def bio_bio(notas, cuando):
        tit = [_palabras(a["titulo"]) for i in range(4) for a in leer_jsonl(DATOS / "articulos" / f"{(hoy() - dt.timedelta(days=i)).isoformat()}.jsonl")
               if a.get("fuente") == "Radio Bío-Bío" and a.get("titulo")]
        si = [s for s in notas if any(len(_palabras(s.replace("-", " ")) & t) >= 0.7 * max(1, len(_palabras(s.replace("-", " ")))) for t in tit)]
        print(f"Bío-Bío, {cuando}: {len(si)} de las {len(notas)} notas del sitio ({100 * len(si) / max(1, len(notas)):.0f} %)")
        return [s for s in notas if s not in si]
    notas = _portada_bio_bio()
    antes, n0 = foto()
    bio_bio(notas, "como quedó guardado esta mañana")
    original, pedidos = rm._google_consulta, []
    rm._google_consulta = lambda q: pedidos.append(q) or original(q)
    t0 = time.time()
    estado = rm.recolectar()
    print(f"Recolección completa: {time.time() - t0:.0f} s, {len(pedidos)} consultas de un solo medio, {estado['titulares']} publicaciones nuevas,"
          f" Google {estado['google']}")
    print("Medios grandes anotados:", len(rm.GRANDES), sorted(rm.GRANDES))
    despues, n1 = foto()
    print("Publicaciones guardadas por día (sin Instagram), antes y después:", {d: (n0[d], n1[d]) for d in sorted(n1)})
    ayer = (hoy() - dt.timedelta(days=1)).isoformat()
    print("Lo que más creció ayer:", [(f, antes[d, f], k) for (d, f), k in sorted(despues.items(), key=lambda x: antes[x[0]] - x[1]) if d == ayer][:26])
    print("  faltan:", bio_bio(notas, "después de la recolección nueva")[:12])
    for h in (3, 9):
        for g in rm.GRANDES.values():
            g["leido"] = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=h)).isoformat()
        rm.escribir_json(rm.RUTA_GRANDES, rm.GRANDES)
        pedidos.clear()
        t0 = time.time()
        rm.EN_TOPE.clear()
        k = rm.leer_grandes()
        print(f"Tanda con {h} h desde la última lectura: {len(pedidos)} consultas, {time.time() - t0:.0f} s, {k} nuevas, incompletos {sorted(rm.EN_TOPE)}")
        bio_bio(notas, f"con la tanda de {h} h")


def ensayo_ia(fechas: list[str]) -> None:
    cfg = ajustes()
    if not marcos._cliente():
        sys.exit("Falta ANTHROPIC_API_KEY.")
    arriba, _ = seleccion.bloques(cfg)
    tam = lambda n: len({a["fuente"] for a in n["articulos"]})  # noqa: E731
    con_vigia = seleccion._con_vigia
    for texto in fechas:
        fecha = dt.date.fromisoformat(texto)
        USO_IA.clear()
        arts = articulos_recientes(cfg["ventana_dias"], fecha)
        previos = articulos_recientes(cfg["ventana_dias"], fecha - dt.timedelta(days=cfg["ventana_dias"]))
        agenda.clasificar(arts + previos, con_ia=False)
        todas = narrativas.dividir_grandes(marcos.fusionar(narrativas.detectar(fecha, arts, previos)), previos)
        sin = {}

        def espia(top, *a, **k):
            sin["top"] = [(n.get("nombre"), tam(n)) for n in top]
            sin["llamadas"] = sum(d["llamadas"] for d in USO_IA.values())
            return con_vigia(top, *a, **k)
        seleccion._con_vigia = espia
        e = seleccion.elegir(todas, previos, cfg, arts, fecha)
        print(f"\n===== {texto}: {len(arts)} publicaciones, {sum(1 for a in arts if a.get('canal') == 'instagram')} de Instagram")
        print("SIN VIGÍA:", len(sin.get("top", [])), "narrativas · llamadas a la IA:", sin.get("llamadas"))
        for n in e["top"]:
            marca = "NUEVA " if (n.get("nombre"), tam(n)) not in sin.get("top", []) else "      "
            print(f"   {marca}{tam(n):3} {n.get('tema', '')[:16]:16} {n.get('nombre')}")
        print("   SALIERON:", [x for x in sin.get("top", []) if x[0] not in {n.get("nombre") for n in e["top"]}])
        print("VIGÍA:", json.dumps(e["vigia"], ensure_ascii=False, indent=1))
        print("USO:", json.dumps({k: v for k, v in USO_IA.items()}, ensure_ascii=False))


if __name__ == "__main__":
    {"google": ensayo_google, "estrategias": ensayo_estrategias, "final": ensayo_final, "ia": lambda: ensayo_ia(sys.argv[2:])}[sys.argv[1]]()
