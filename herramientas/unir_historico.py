"""Une las carpetas data/articulos que dejó cada trabajo del histórico en la carpeta del repositorio.

    python herramientas/unir_historico.py carpeta1 carpeta2 ...

No repite enlaces que ya estén guardados.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "data" / "articulos"


def leer(ruta: Path) -> list[dict]:
    filas = []
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            try:
                filas.append(json.loads(linea))
            except ValueError:
                pass
    return filas


def main(carpetas: list[str]) -> None:
    DESTINO.mkdir(parents=True, exist_ok=True)
    nuevos = 0
    por_dia: dict[str, list[dict]] = {}
    for c in carpetas:
        for archivo in Path(c).rglob("*.jsonl"):
            por_dia.setdefault(archivo.name, []).extend(leer(archivo))
    for nombre, filas in sorted(por_dia.items()):
        ruta = DESTINO / nombre
        actuales = leer(ruta)
        ya = {a.get("enlace") for a in actuales}
        extra = []
        for f in filas:
            if f.get("enlace") and f["enlace"] not in ya:
                ya.add(f["enlace"])
                extra.append(f)
        if extra:
            with ruta.open("a", encoding="utf-8") as fh:
                for f in extra:
                    fh.write(json.dumps(f, ensure_ascii=False) + "\n")
            nuevos += len(extra)
    print(f"{nuevos} publicaciones históricas agregadas")


if __name__ == "__main__":
    main(sys.argv[1:])
