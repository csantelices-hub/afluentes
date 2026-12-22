"""Arma las ediciones que dejan la planilla «Fuentes de Afluentes» igual a config/nichos.yaml.

Es el camino inverso de planilla_a_nichos.py: cuando Claude cambia fuentes en el repositorio, este script compara
con la planilla y escribe un `applyEdits` listo para el conector Claude Docs (ver CLAUDE.md).

Uso:
    python herramientas/nichos_a_planilla.py filas.json base [extras.json] > edits.json

- filas.json: la hoja «Fuentes» leída completa (lista de filas, la primera con los encabezados).
- base: la revisión de la planilla en que se leyó (el `revision` de readCells).
- extras.json (opcional): {"Nombre de la fuente": {"estado": ..., "ultima": "AAAA-MM-DD", "notas": ...,
  "verificado": ...}} para las filas nuevas o cambiadas (lo que el repo no sabe: estado, notas, de dónde sale el dato).
  Si trae "cambio_motivo", se usa en la pestaña de cambios.

Escribe en la salida estándar un objeto {"payload": {...applyEdits...}, "resumen": {...}}. Las filas nuevas van al
final de la hoja; las quitadas se borran de abajo hacia arriba (para que no se corran los números de fila); todo
queda anotado en una pestaña «Cambios <día> <mes>».
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from planilla_a_nichos import COLUMNAS, ARCHIVO, _texto  # noqa: E402

CAMPOS = ["dominio", "instagram", "youtube", "region", "postura", "secundario", "rss", "x"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic"]


def _col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def main() -> None:
    filas = json.load(open(sys.argv[1], encoding="utf-8"))
    base = int(sys.argv[2])
    extras = json.load(open(sys.argv[3], encoding="utf-8")) if len(sys.argv) > 3 else {}
    nichos = yaml.safe_load(ARCHIVO.read_text(encoding="utf-8"))["nichos"]
    nombre_nicho = {nid: n["nombre"] for nid, n in nichos.items()}
    cab = [_texto(c).lower() for c in filas[0]]
    idx = {COLUMNAS[c]: i for i, c in enumerate(cab) if c in COLUMNAS}
    i_estado = next((i for i, c in enumerate(cab) if c.startswith("estado")), None)
    i_ultima = next((i for i, c in enumerate(cab) if c.startswith("última") or c.startswith("ultima")), None)
    i_notas = cab.index("notas") if "notas" in cab else None
    i_verif = next((i for i, c in enumerate(cab) if c.startswith("verificado")), None)
    ancho = len(filas[0])

    repo = {}
    for nid, n in nichos.items():
        for f in n.get("fuentes") or []:
            repo[f["nombre"]] = (nid, f)
    hoja = {}
    for k, fila in enumerate(filas[1:], start=2):
        nombre = _texto(fila[idx["nombre"]]) if idx["nombre"] < len(fila) else ""
        if nombre:
            hoja[nombre] = (k, fila)

    def valor(nid, f, campo):
        v = f.get(campo)
        if campo == "secundario" and v:
            return nombre_nicho.get(v, v)
        return v

    edits, cambios, resumen = [], [], {"cambiadas": [], "agregadas": [], "quitadas": []}
    for nombre, (nid, f) in repo.items():
        if nombre not in hoja:
            continue
        k, fila = hoja[nombre]
        dif = []
        for campo in ["nicho"] + CAMPOS:
            if campo not in idx:
                continue
            actual = _texto(fila[idx[campo]]) if idx[campo] < len(fila) else ""
            nuevo = nombre_nicho[nid] if campo == "nicho" else (valor(nid, f, campo) or "")
            if str(actual) != str(nuevo):
                dif.append((campo, actual, nuevo))
                edits.append({"kind": "writeCells", "sheet": "Fuentes", "topLeft": f"{_col(idx[campo])}{k}",
                              "rows": [[nuevo or None]]})
        if dif:
            ex = extras.get(nombre, {})
            for clave, i in (("estado", i_estado), ("verificado", i_verif), ("notas", i_notas)):
                if ex.get(clave) and i is not None:
                    edits.append({"kind": "writeCells", "sheet": "Fuentes", "topLeft": f"{_col(i)}{k}", "rows": [[ex[clave]]]})
            if ex.get("ultima") and i_ultima is not None:
                edits.append({"kind": "writeCells", "sheet": "Fuentes", "topLeft": f"{_col(i_ultima)}{k}",
                              "rows": [[{"date": ex["ultima"]}]]})
            texto = "; ".join(f"{c}: {a or '—'} → {n or '—'}" for c, a, n in dif)
            cambios.append([nombre, texto, ex.get("cambio_motivo") or ex.get("verificado") or ""])
            resumen["cambiadas"].append(nombre)

    nuevas = [(n, nid, f) for n, (nid, f) in repo.items() if n not in hoja]
    ultima_fila = len(filas)
    filas_nuevas = []
    for nombre, nid, f in nuevas:
        ex = extras.get(nombre, {})
        fila = [None] * ancho
        fila[idx["nicho"]] = nombre_nicho[nid]
        fila[idx["nombre"]] = nombre
        for campo in CAMPOS:
            if campo in idx and valor(nid, f, campo):
                fila[idx[campo]] = valor(nid, f, campo)
        if i_estado is not None:
            fila[i_estado] = ex.get("estado") or "Nueva, por verificar"
        if i_ultima is not None and ex.get("ultima"):
            fila[i_ultima] = {"date": ex["ultima"]}
        if i_notas is not None and ex.get("notas"):
            fila[i_notas] = ex["notas"]
        if i_verif is not None and ex.get("verificado"):
            fila[i_verif] = ex["verificado"]
        filas_nuevas.append(fila)
        cambios.append([nombre, f"Agregada ({nombre_nicho[nid]})", ex.get("cambio_motivo") or ex.get("notas") or ""])
        resumen["agregadas"].append(nombre)
    if filas_nuevas:
        edits.append({"kind": "writeCells", "sheet": "Fuentes", "topLeft": f"A{ultima_fila + 1}", "rows": filas_nuevas})

    quitadas = sorted(((k, n) for n, (k, fila) in hoja.items() if n not in repo), reverse=True)
    for k, nombre in quitadas:
        fila = hoja[nombre][1]
        ex = extras.get(nombre, {})
        nicho_txt = _texto(fila[idx["nicho"]])
        cambios.append([nombre, f"Eliminada (era {nicho_txt})", ex.get("cambio_motivo") or ""])
        edits.append({"kind": "deleteRows", "sheet": "Fuentes", "rows": str(k)})
        resumen["quitadas"].append(nombre)

    if cambios:
        hoy = dt.date.today()
        pestaña = f"Cambios {hoy.day} {MESES[hoy.month - 1]}"
        if len(sys.argv) > 4:
            pestaña = sys.argv[4]
        edits.append({"kind": "addSheet", "name": pestaña})
        edits.append({"kind": "writeCells", "sheet": pestaña, "topLeft": "A1", "rows": [["Fuente", "Cambio", "Motivo"]] + cambios})
    print(json.dumps({"payload": {"kind": "applyEdits", "base": base, "edits": edits}, "resumen": resumen},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
