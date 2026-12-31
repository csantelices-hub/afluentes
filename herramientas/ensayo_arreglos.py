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
    ensayo_google() if sys.argv[1] == "google" else ensayo_ia(sys.argv[2:])
