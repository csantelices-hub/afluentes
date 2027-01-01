"""Continuidad de las narrativas entre días: un título fijo y genérico para cada una (Cata, 29-dic-2026).

Cada corrida arma las narrativas desde cero y la IA las nombra de nuevo, así que el nombre cambiaba de un día a otro
(«Derrame…», «Crisis…», «Contaminación…») y no había historia confiable de cada una. Ahora cada narrativa del día se
busca en el registro (estado/narrativas_registro.json) por las publicaciones que comparte con las de días anteriores
(la ventana de 7 días hace que se repitan muchas): si comparte al menos `continuidad_solape` de las suyas con una
narrativa vista en los últimos `continuidad_dias` días, es la misma y conserva su identificador y su título. Si no, es
nueva y la IA le pone un título genérico, que no cambia mientras siga apareciendo («Contaminación del río Mapocho»);
el nombre concreto del día queda como «Hoy: …». Una corrección de nombre del equipo cambia el título fijo.

Una narrativa que pasa más de `continuidad_dias` días sin aparecer se cierra; si vuelve, es nueva y se anota de cuál
viene («volvio_de»).
"""
from __future__ import annotations

import datetime as dt

from .comun import DATOS, ajustes, correcciones, escribir_json, extraer_json, leer_json, log, preguntar_claude

RUTA = DATOS / "estado" / "narrativas_registro.json"
MAX_CLAVES = 600  # publicaciones que se guardan por narrativa para comparar con los días siguientes
GUARDAR_DIAS = 60  # narrativas cerradas hace más que esto se borran del registro


def _claves(n: dict) -> set[str]:
    return {a.get("enlace") or f"{a.get('fuente')}|{a.get('titulo', '')[:120]}" for a in n.get("articulos") or []}


def _solape(a: set, b: set) -> float:
    return len(a & b) / min(len(a), len(b)) if a and b else 0.0


def _titulo_del_equipo(nombre: str) -> str | None:
    from .marcos import coincide
    for e in correcciones()["ejemplos"]:
        d = str(e.get("decision", ""))
        if d.startswith("nombre:") and coincide(nombre, str(e.get("narrativa", "")), estricto=True):
            return d[7:].strip()
    return None


def _titulos_genericos(nuevas: list[dict], cliente) -> list[str | None]:
    """Un título genérico para cada narrativa nueva, en una sola llamada. None si la IA no responde."""
    if not nuevas or not cliente:
        return [None] * len(nuevas)
    lista = "\n".join(f"{k}: «{n.get('nombre', '')}» — {n.get('resumen', '')[:220]}" for k, n in enumerate(nuevas))
    prompt = ("Estas son narrativas nuevas de la semana en medios y redes chilenas (número: nombre del día — resumen). "
              "Para cada una escribe un título genérico de 3 a 6 palabras que siga sirviendo durante días aunque la "
              "noticia avance: el hecho o el debate de fondo, no la novedad del día («Contaminación del río Mapocho», "
              "no «SMA extiende la paralización hasta el 15 de enero»; «Reajuste del sector público», no «Senado "
              "despacha el reajuste»). Neutro, sin calificativos, sin nombres de personas privadas, con el lugar o la "
              "institución si ayudan a reconocerlo.\n\n" + lista +
              "\n\nResponde solo con un objeto JSON {\"número\": \"título\"}, sin texto antes ni después.")
    try:
        res = extraer_json(preguntar_claude("titulos", prompt, 40 * len(nuevas) + 100, cliente)) or {}
    except Exception as exc:
        log.warning("La IA no pudo poner títulos fijos a %s narrativas nuevas: %s", len(nuevas), exc)
        return [None] * len(nuevas)
    return [str(res.get(str(k)) or "").strip() or None for k in range(len(nuevas))]


def asignar(narrativas: list[dict], fecha: dt.date, cliente=None) -> dict:
    """Marca en cada narrativa: id_estable, titulo (fijo), desde (primer día) y dias (en cuántas corridas apareció).
    Devuelve un resumen para el registro de la corrida."""
    cfg = ajustes()
    dias = cfg.get("continuidad_dias", 7)
    umbral = cfg.get("continuidad_solape", 0.3)
    registro = leer_json(RUTA, {})
    hoy_iso = fecha.isoformat()
    limite = (fecha - dt.timedelta(days=dias)).isoformat()
    activas = {k: v for k, v in registro.items() if v["ultima"] >= limite}  # incluye una corrida repetida hoy
    cerradas = {k: v for k, v in registro.items() if v["ultima"] < limite}
    claves = [_claves(n) for n in narrativas]
    # Pares (narrativa de hoy, narrativa del registro) de mayor a menor solape: cada una se empareja una sola vez.
    pares = sorted(((_solape(c, set(v["claves"])), i, k) for i, c in enumerate(claves) for k, v in activas.items()),
                   reverse=True)
    elegida, usadas = {}, set()
    for s, i, k in pares:
        if s < umbral:
            break
        if i not in elegida and k not in usadas:
            elegida[i] = k
            usadas.add(k)
    nuevas = [i for i in range(len(narrativas)) if i not in elegida]
    titulos = _titulos_genericos([narrativas[i] for i in nuevas], cliente)
    sin_titulo = 0
    for i, t in zip(nuevas, titulos):
        n = narrativas[i]
        # Número libre: si la corrida se repite el mismo día, el registro ya tiene narrativas creadas hoy. Antes se
        # reusaba el número y dos narrativas quedaban con el mismo título (31-dic-2026: el desempleo salió como «Ataque
        # militar de Estados Unidos a Cuba»).
        libre = i
        while (k := f"N{fecha.strftime('%Y%m%d')}-{libre:02d}") in registro:
            libre += 1
        if not t:
            sin_titulo += 1
        volvio = max(((_solape(claves[i], set(v["claves"])), kk) for kk, v in cerradas.items()), default=(0, None))
        registro[k] = {"titulo": t or n.get("nombre") or k, "titulo_ia": bool(t), "creada": hoy_iso, "ultima": hoy_iso,
                       "dias": 0, "nombres": [], "claves": []}
        if volvio[0] >= umbral:
            registro[k]["volvio_de"] = volvio[1]
        elegida[i] = k
    for i, k in elegida.items():
        n, r = narrativas[i], registro[k]
        corregido = _titulo_del_equipo(n.get("nombre") or "") or _titulo_del_equipo(r["titulo"])
        if corregido:
            r["titulo"] = corregido
        if r["ultima"] < hoy_iso or not r["dias"]:  # una corrida repetida el mismo día no suma otro día
            r["dias"] += 1
        r["ultima"] = hoy_iso
        if n.get("nombre") and n["nombre"] not in r["nombres"]:
            r["nombres"] = (r["nombres"] + [n["nombre"]])[-10:]
        r["claves"] = sorted(claves[i])[:MAX_CLAVES]
        n.update({"id_estable": k, "titulo": r["titulo"], "desde": r["creada"], "dias_activa": r["dias"]})
        if r.get("volvio_de"):
            n["volvio_de"] = r["volvio_de"]
    borrar = (fecha - dt.timedelta(days=GUARDAR_DIAS)).isoformat()
    escribir_json(RUTA, {k: v for k, v in registro.items() if v["ultima"] >= borrar})
    resumen = {"siguen": len(narrativas) - len(nuevas), "nuevas": len(nuevas), "sin_titulo_ia": sin_titulo}
    log.info("Continuidad: %s narrativas siguen de días anteriores, %s nuevas (%s sin título de la IA)",
             resumen["siguen"], resumen["nuevas"], sin_titulo)
    return resumen
