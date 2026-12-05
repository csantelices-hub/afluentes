"""Genera titulares y búsquedas inventados para probar el dashboard sin internet.

    AFLUENTES_DATOS=/tmp/af/data AFLUENTES_SITIO=/tmp/af/site python herramientas/datos_de_ejemplo.py
    AFLUENTES_DATOS=/tmp/af/data AFLUENTES_SITIO=/tmp/af/site python -m afluentes.main --sin-red

Nunca correr sobre la carpeta data/ real: los titulares son ficticios.
"""
from __future__ import annotations

import datetime as dt
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from afluentes.comun import DATOS, RAIZ, anexar_jsonl, escribir_json, hoy, nichos  # noqa: E402
from afluentes.tendencias import REGIONES  # noqa: E402

if DATOS.resolve() == (RAIZ / "data").resolve():
    sys.exit("Define AFLUENTES_DATOS con una carpeta de prueba: esto genera datos ficticios.")

random.seed(7)
# (búsqueda, plantillas de titular, nichos donde aparece, día de entrada, índice de búsqueda, semana previa?)
TEMAS = [
    ("ola de calor", ["Ola de calor obliga a suspender clases en {lugar}", "Calor en las salas de clases: apoderados piden medidas en {lugar}",
                      "Cómo proteger a los niños del calor extremo en {lugar}", "Memes del calor en las salas de clases se toman las redes",
                      "Calor extremo en {lugar}: colegios sin ventilación"],
     ["hogar", "salud", "humor", "futbol", "jovenes", "regiones", "farandula", "ambientalismo", "izquierda", "derecha"], 6, 82, True),
    ("cuenta del agua", ["Cuenta del agua sube en {lugar} por la sequía", "Alza en la cuenta del agua preocupa a vecinos de {lugar}",
                         "Sequía encarece la cuenta del agua en {lugar}", "Tarifa del agua: cuánto subirá la cuenta en {lugar}"],
     ["finanzas", "hogar", "regiones", "derecha", "ambientalismo", "izquierda"], 5, 55, True),
    ("mascotas incendio", ["Rescatan mascotas atrapadas por incendio forestal en {lugar}", "Voluntarios rescatan perros y gatos del incendio en {lugar}",
                           "Mascotas heridas por incendio forestal reciben atención en {lugar}"],
     ["mascotas", "farandula", "hogar", "jovenes", "humor", "regiones"], 4, 30, False),
    ("litio", ["Litio en salares: comunidades de {lugar} piden consulta", "Explotación de litio en salares de {lugar} genera debate",
               "Empresa estatal de litio avanza en salares de {lugar}"],
     ["ambientalismo", "pueblos", "finanzas", "tecnologia"], 6, 48, True),
    ("marcha proyecto minero", ["Marcha contra proyecto minero en {lugar} reúne a vecinos", "Organizaciones marchan contra proyecto minero en {lugar}",
                                "Marcha por proyecto minero en {lugar} pide evaluación ambiental"],
     ["ambientalismo", "izquierda"], 3, 12, True),
    ("precio alimentos", ["Precio de alimentos sube por la sequía en {lugar}", "Sequía dispara el precio de frutas y verduras en {lugar}",
                          "Feriantes de {lugar} explican alza en precio de alimentos por la sequía"],
     ["finanzas", "hogar", "regiones"], 2, 35, False),
]
RELLENO = ["Resultado del partido en {lugar}", "Estreno de serie nacional en {lugar}", "Nueva app para pagar el transporte en {lugar}",
           "Feria gastronómica en {lugar} este fin de semana", "Cambios en el tránsito de {lugar}", "Concierto gratuito en {lugar}",
           "Temporada de cruceros en {lugar}", "Encuesta muestra preocupación por seguridad en {lugar}"]
LUGARES = ["Santiago", "Valparaíso", "Concepción", "Temuco", "Antofagasta", "Puerto Montt", "La Serena", "Talca", "Rancagua", "Arica"]


def relleno():
    """Titular de relleno casi único, para que no forme narrativas propias."""
    inventada = lambda: "".join(random.choice(SILABAS) for _ in range(3))
    verbo = random.choice(["presenta", "inaugura", "suspende", "celebra", "lanza", "cierra", "abre", "posterga"])
    return f"{inventada().capitalize()} {inventada()} {verbo} {inventada()} en {{lugar}}"


SILABAS = ["ba", "ce", "di", "fo", "gu", "la", "me", "ni", "po", "ru", "sa", "te", "vi", "zo", "qui", "tra", "ple", "dro"]


def fuentes_de(nid):
    return [f for f in nichos()[nid].get("fuentes") or [] if f.get("dominio")]


def titular(plantilla, nid, f, fecha, k):
    return {"titulo": plantilla.format(lugar=random.choice(LUGARES)), "enlace": f"https://{f['dominio']}/ejemplo/{fecha}/{k}",
            "fecha": fecha.isoformat(), "fuente": f["nombre"], "dominio": f["dominio"], "nicho": nid,
            "secundario": f.get("secundario"), "region": f.get("region"), "origen": "ejemplo"}


def main():
    fin = hoy()
    por_dia, k = {}, 0
    for dias_atras in range(0, 63):
        fecha = fin - dt.timedelta(days=dias_atras)
        for nid in nichos():
            for f in fuentes_de(nid):
                for _ in range(random.randint(0, 2)):
                    k += 1
                    por_dia.setdefault(fecha, []).append(titular(relleno(), nid, f, fecha, k))
    for busq, plantillas, ns, entrada, _, previa in TEMAS:
        for i, nid in enumerate(ns):
            for f in fuentes_de(nid)[:3]:
                for semana in ([0, 1] if previa else [0]):
                    if semana == 1 and i >= max(2, len(ns) // 2):
                        continue
                    dia = min(6, max(0, entrada - i // 2)) + 7 * semana
                    k += 1
                    fecha = fin - dt.timedelta(days=dia)
                    por_dia.setdefault(fecha, []).append(titular(random.choice(plantillas), nid, f, fecha, k))
    for fecha, filas in por_dia.items():
        anexar_jsonl(DATOS / "articulos" / f"{fecha.isoformat()}.jsonl", filas)

    from afluentes.comun import temas_fijos
    terminos = {}
    from afluentes.comun import normalizar
    for busq, plantillas, _ns, _e, indice, _p in TEMAS:
        terminos[busq] = indice
        # sin IA, el término de búsqueda es la palabra o par de palabras más distintiva del grupo
        for pl in plantillas:
            pal = [w for w in normalizar(pl.replace("{lugar}", "")).replace(":", " ").split() if len(w) > 2]
            for w in pal + [f"{a} {b}" for a, b in zip(pal, pal[1:])]:
                terminos.setdefault(w, indice)
    for t in temas_fijos():
        terminos[t["busqueda"]] = random.randint(10, 70)
    salida = {}
    for term, indice in terminos.items():
        serie, base = [], max(5, indice - 25)
        for d in range(90, 0, -1):
            v = base + (indice - base) * max(0, 1 - d / 14) + random.randint(-4, 4)
            serie.append(((fin - dt.timedelta(days=d)).isoformat(), max(0, min(100, round(v)))))
        regs = {c: random.randint(10, 100) for c, _ in REGIONES}
        regs[max(regs, key=regs.get)] = 100
        salida[term] = {"serie": serie, "regiones": regs}
    escribir_json(DATOS / "tendencias" / "ultimo.json", {"fecha": fin.isoformat(), "terminos": salida})
    escribir_json(DATOS / "estado" / "fuentes.json", {"fecha": fin.isoformat(), "titulares": k, "fuentes_sin_datos": [
        {"fuente": f["nombre"], "nicho": "regiones", "motivo": "sin titulares"} for f in fuentes_de("regiones")[:2]]})
    print(f"{k} titulares de ejemplo en {DATOS}")


if __name__ == "__main__":
    main()
