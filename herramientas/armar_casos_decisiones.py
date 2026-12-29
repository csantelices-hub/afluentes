"""Arma (o completa) los casos de prueba de las decisiones del equipo: herramientas/validacion/casos_decisiones.json.

Cada decisión de config/correcciones_ia.yaml (ejemplos queda / fuera / tema / nombre y pares unir / no_unir) se guarda
con los titulares reales de esa narrativa, para que herramientas/probar_decisiones.py compruebe que la IA la sigue
respetando cuando cambian las reglas. Como en codificacion_humana.json, no se guarda el texto (el repositorio es
público y hay publicaciones de cuentas de personas): cada titular va como fuente, fecha y clave, y se busca en data/.

De dónde salen los titulares, en este orden: los tableros publicados (data/historial, 5 por narrativa), las candidatas
que revisó la IA (estado/narrativas_ia_semana.json, 3 por candidata) y, si faltan, los titulares de los 10 días
anteriores a la decisión que tienen las palabras del nombre. Una decisión que ya tiene caso no se toca.

Uso (con data/ bajada; ver CLAUDE.md):
    python herramientas/armar_casos_decisiones.py
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from afluentes import marcos  # noqa: E402
from afluentes.comun import DATOS, articulos_recientes, correcciones, leer_json, normalizar  # noqa: E402
from herramientas.probar_temas import clave  # noqa: E402

RUTA = Path(__file__).resolve().parent / "validacion" / "casos_decisiones.json"
MAXIMO = 12


def _publicadas() -> list[tuple[str, list[dict]]]:
    salida = []
    for ruta in sorted((DATOS / "historial").glob("*.json")):
        for n in leer_json(ruta, {}).get("narrativas") or []:
            salida.append((n.get("nombre") or "", [dict(t, fecha=t.get("fecha") or ruta.stem) for t in n.get("titulares") or []]))
    for fecha, r in leer_json(DATOS / "estado" / "narrativas_ia_semana.json", {}).items():
        for x in r.get("detalle") or []:
            salida.append((x.get("nombre") or "", [{"titulo": t, "fecha": fecha} for t in x.get("ejemplos") or []]))
    return salida


def _por_palabras(nombre: str, hasta: dt.date, cache: dict) -> list[dict]:
    raices = marcos._raices(nombre)
    if len(raices) < 2:
        return []
    if hasta not in cache:
        cache[hasta] = articulos_recientes(10, hasta)
    elegidos = []
    for a in cache[hasta]:
        palabras = {w[:5] for w in normalizar(a["titulo"]).split()}
        if len(raices & palabras) >= min(3, len(raices)):
            elegidos.append(a)
    return elegidos


def titulares(nombre: str, fecha: str, publicadas: list, cache: dict, indice: dict) -> list[dict]:
    """Hasta MAXIMO titulares de la narrativa, como fuente / fecha / clave (solo los que están en data/)."""
    vistos, filas = set(), []

    def sumar(titulo, fuente, dia):
        k = clave(titulo)
        if not fuente:  # los ejemplos de la IA no traen fuente: se busca el titular en los datos
            fuente, dia = indice.get(k, (None, None))
        if fuente and (fuente, dia, k) not in vistos and len(filas) < MAXIMO:
            vistos.add((fuente, dia, k))
            filas.append({"fuente": fuente, "fecha": dia, "clave": k})
    for n, tits in publicadas:
        if marcos.coincide(n, nombre):
            for t in tits:
                sumar(t["titulo"], t.get("fuente"), t.get("fecha"))
    # Con 2 palabras salían titulares de otra cosa («Gabriel Boric» trajo el ataque a Cuba en vez de su matrimonio):
    # se exigen 3, y la decisión que no junta titulares queda sin caso (se informa al final).
    if len(filas) < 6:
        for a in _por_palabras(nombre, dt.date.fromisoformat(fecha), cache):
            sumar(a["titulo"], a["fuente"], a["fecha"])
    return filas


def main() -> None:
    c = correcciones()
    casos = leer_json(RUTA, {"nota": "", "casos": []})
    hechos = {(x["tipo"], x["nombre"], x.get("esperado")) for x in casos["casos"]}
    publicadas, cache = _publicadas(), {}
    indice = {}
    for a in articulos_recientes(120, dt.date.today()):
        indice.setdefault(clave(a["titulo"]), (a["fuente"], a["fecha"]))
    nuevos = 0
    for e in c["ejemplos"]:
        d = str(e.get("decision", ""))
        tipo = "nombre" if d.startswith("nombre:") else "tema" if d.startswith("tema:") else d
        esperado = d.split(":", 1)[1].split("+")[0].strip() if ":" in d else d  # el tema principal
        if (tipo, e["narrativa"], esperado) in hechos:
            continue
        filas = titulares(e["narrativa"], str(e["fecha"]), publicadas, cache, indice)
        if len(filas) < 3:
            print(f"{tipo:7} sin titulares suficientes: {e['narrativa']} (queda sin caso de prueba)")
            continue
        casos["casos"].append({"tipo": tipo, "nombre": e["narrativa"], "esperado": esperado, "fecha": str(e["fecha"]),
                               "motivo": e.get("motivo", ""), "filas": filas})
        nuevos += 1
        print(f"{tipo:7} {len(filas):2} titulares  {e['narrativa']}")
    for k in ("unir", "no_unir"):
        for p in c[k]:
            nombre = f"{p['a']} | {p['b']}"
            if (k, nombre, None) in hechos:
                continue
            a = titulares(p["a"], str(p["fecha"]), publicadas, cache, indice)
            b = titulares(p["b"], str(p["fecha"]), publicadas, cache, indice)
            casos["casos"].append({"tipo": k, "nombre": nombre, "a": p["a"], "b": p["b"], "fecha": str(p["fecha"]),
                                   "motivo": p.get("motivo", ""), "filas_a": a, "filas_b": b})
            nuevos += 1
            print(f"{k:7} {len(a):2} + {len(b):2} titulares  {nombre}")
    casos["nota"] = ("Casos de prueba de las decisiones del equipo (config/correcciones_ia.yaml). Los titulares van como "
                     "fuente, fecha y clave (sha256 de las 4 primeras palabras normalizadas) y se buscan en data/. Los "
                     "arma herramientas/armar_casos_decisiones.py; los prueba herramientas/probar_decisiones.py.")
    RUTA.write_text(json.dumps(casos, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"\n{nuevos} casos nuevos; {len(casos['casos'])} en total")


if __name__ == "__main__":
    main()
