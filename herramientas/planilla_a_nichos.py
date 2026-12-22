"""Regenera config/nichos.yaml desde la planilla maestra de fuentes.

La planilla "Fuentes de Afluentes" (Claude Sheets) y config/nichos.yaml deben tener
siempre las mismas fuentes. No hay copia diaria: cada cambio se hace en los dos lados
en el mismo momento (ver CLAUDE.md). Con --revisar sirve para comprobar que coinciden.

Uso:
    python herramientas/planilla_a_nichos.py filas.json            # escribe config/nichos.yaml
    python herramientas/planilla_a_nichos.py filas.json --revisar  # solo informa, no escribe

Las filas con estado «Propuesta…» no se copian hasta que alguien cambie su estado
(por ejemplo, a «Nueva, por verificar»).

`filas.json` es una lista de filas (listas), la primera con los encabezados, tal
como se leen de la planilla. Las columnas se reconocen por su encabezado, así que
se pueden reordenar; las que no se reconocen (por ejemplo "Notas") se ignoran.

Imprime un informe en JSON: fuentes agregadas, quitadas y cambiadas, y avisos
(nichos que no existen, nombres repetidos, filas sin dónde leerlas, posturas raras).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
ARCHIVO = RAIZ / "config" / "nichos.yaml"

# encabezado de la planilla → campo de nichos.yaml
COLUMNAS = {
    "nicho": "nicho",
    "fuente": "nombre",
    "sitio web": "dominio",
    "instagram": "instagram",
    "youtube": "youtube",
    "región": "region",
    "region": "region",
    "postura": "postura",
    "nicho secundario": "secundario",
    "rss": "rss",
    "x": "x",
}
ORDEN = ["nombre", "dominio", "rss", "instagram", "youtube", "x", "region", "postura", "secundario"]
POSTURAS = {"derecha", "centro", "izquierda"}
# Si la planilla trae muchas menos fuentes que el repo, probablemente se borró algo por error.
MINIMO_PROPORCION = 0.8


def _texto(v) -> str:
    if v is None:
        return ""
    if isinstance(v, dict):  # celdas con formato o fórmula
        v = v.get("value", v.get("shown", v.get("markdown", "")))
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _limpiar(campo: str, valor: str) -> str:
    if campo in ("instagram", "x"):
        valor = valor.lstrip("@")
    if campo == "dominio":
        for pref in ("https://", "http://", "www."):
            if valor.lower().startswith(pref):
                valor = valor[len(pref):]
        valor = valor.rstrip("/")
    if campo == "postura":
        valor = valor.lower()
    return valor


def _encabezado_yaml(texto: str) -> str:
    lineas = []
    for l in texto.splitlines():
        if l.startswith("#") or not l.strip():
            lineas.append(l)
        else:
            break
    return "\n".join(lineas).rstrip() + "\n"


def _flujo(f: dict) -> str:
    ordenado = {k: f[k] for k in ORDEN if f.get(k)}
    return yaml.safe_dump(ordenado, default_flow_style=True, allow_unicode=True, sort_keys=False, width=100000).strip()


def convertir(filas: list[list], actual_texto: str) -> tuple[str, dict]:
    actual = yaml.safe_load(actual_texto)["nichos"]
    por_nombre = {n["nombre"].strip().lower(): nid for nid, n in actual.items()}
    por_id = {nid.lower(): nid for nid in actual}

    cab = [_texto(c).lower() for c in filas[0]]
    idx = {COLUMNAS[c]: i for i, c in enumerate(cab) if c in COLUMNAS}
    # Las filas cuyo estado empieza con «Propuesta» esperan que el equipo las apruebe: no se copian.
    i_estado = next((i for i, c in enumerate(cab) if c.startswith("estado")), None)
    if "nicho" not in idx or "nombre" not in idx:
        raise SystemExit("La planilla debe tener las columnas «Nicho» y «Fuente».")

    avisos: list[str] = []
    nuevas: dict[str, list[dict]] = {nid: [] for nid in actual}
    vistos: dict[str, set] = {nid: set() for nid in actual}
    for n_fila, fila in enumerate(filas[1:], start=2):
        celdas = {campo: _limpiar(campo, _texto(fila[i]) if i < len(fila) else "") for campo, i in idx.items()}
        if not any(celdas.values()):
            continue
        if i_estado is not None and i_estado < len(fila) and _texto(fila[i_estado]).lower().startswith("propuesta"):
            avisos.append(f"Fila {n_fila} ({celdas.get('nombre', '')}): propuesta sin aprobar; no se copió.")
            continue
        nicho_txt, nombre = celdas.pop("nicho"), celdas.get("nombre", "")
        nid = por_nombre.get(nicho_txt.lower()) or por_id.get(nicho_txt.lower())
        if not nid:
            avisos.append(f"Fila {n_fila} ({nombre or 'sin nombre'}): el nicho «{nicho_txt}» no existe; no se copió.")
            continue
        if not nombre:
            avisos.append(f"Fila {n_fila}: no tiene nombre de fuente; no se copió.")
            continue
        if nombre.lower() in vistos[nid]:
            avisos.append(f"Fila {n_fila}: «{nombre}» está repetida en {actual[nid]['nombre']}; se copió solo la primera.")
            continue
        vistos[nid].add(nombre.lower())
        if celdas.get("secundario"):
            sec = por_nombre.get(celdas["secundario"].lower()) or por_id.get(celdas["secundario"].lower())
            if sec:
                celdas["secundario"] = sec
            else:
                avisos.append(f"Fila {n_fila} ({nombre}): el nicho secundario «{celdas['secundario']}» no existe; se ignoró.")
                celdas.pop("secundario")
        if celdas.get("postura") and celdas["postura"] not in POSTURAS:
            avisos.append(f"Fila {n_fila} ({nombre}): postura «{celdas['postura']}» no es derecha, centro ni izquierda; se ignoró.")
            celdas.pop("postura")
        if not any(celdas.get(k) for k in ("dominio", "rss", "instagram", "youtube", "x")):
            avisos.append(f"Fila {n_fila} ({nombre}): no tiene sitio web, RSS, Instagram, YouTube ni X, así que no se puede leer.")
        nuevas[nid].append({k: v for k, v in celdas.items() if v})

    # informe de cambios
    def clave(nid, f):
        return (nid, f["nombre"].lower())
    antes = {clave(nid, f): f for nid, n in actual.items() for f in (n.get("fuentes") or [])}
    despues = {clave(nid, f): f for nid, fs in nuevas.items() for f in fs}
    nombre_nicho = lambda nid: actual[nid]["nombre"]
    informe = {
        "fuentes_antes": len(antes),
        "fuentes_despues": len(despues),
        "agregadas": [f"{f['nombre']} ({nombre_nicho(k[0])})" for k, f in despues.items() if k not in antes],
        "quitadas": [f"{f['nombre']} ({nombre_nicho(k[0])})" for k, f in antes.items() if k not in despues],
        "cambiadas": [f"{f['nombre']} ({nombre_nicho(k[0])})" for k, f in despues.items()
                      if k in antes and {a: b for a, b in antes[k].items() if b} != f],
        "avisos": avisos,
    }

    salida = [_encabezado_yaml(actual_texto), "nichos:"]
    for nid, n in actual.items():
        salida += [f"  {nid}:", f"    nombre: {n['nombre']}", f"    grupo: {n.get('grupo', '')}", "    fuentes:"]
        salida += [f"      - {_flujo(f)}" for f in nuevas[nid]] or ["      []"]
        salida.append("")
    texto = "\n".join(salida).rstrip() + "\n"
    yaml.safe_load(texto)  # comprueba que el resultado se puede leer
    return texto, informe


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        raise SystemExit(__doc__)
    filas = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    actual_texto = ARCHIVO.read_text(encoding="utf-8")
    texto, informe = convertir(filas, actual_texto)
    seguro = informe["fuentes_despues"] >= MINIMO_PROPORCION * informe["fuentes_antes"] or "--forzar" in sys.argv
    informe["escrito"] = False
    if not seguro:
        informe["avisos"].insert(0, f"La planilla tiene {informe['fuentes_despues']} fuentes y el repo {informe['fuentes_antes']}: "
                                    "parece un borrado por error, así que no se escribió nada. Usa --forzar si fue a propósito.")
    elif "--revisar" not in sys.argv and texto != actual_texto:
        ARCHIVO.write_text(texto, encoding="utf-8")
        informe["escrito"] = True
    print(json.dumps(informe, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
