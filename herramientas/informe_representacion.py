"""Informe mensual de representación: a quién representa la muestra de Afluentes.

Para cada nicho: cuántas fuentes tiene, cuántas publicaron en el período, qué parte de lo publicado aporta frente a
su parte de las fuentes, cuánto pesa su fuente más grande y cuántas fuentes «efectivas» tiene (1 / suma de los
cuadrados de las partes: 10 fuentes con el mismo volumen dan 10; una que publica casi todo da cerca de 1). Además:
volumen por día y por canal, fuentes en silencio, publicaciones por región y atraso de Instagram por nicho.

Sirve para leer las alzas y bajas: si una fuente pesa la mitad de su nicho, lo que «sube en la derecha» puede ser lo
que sube en esa fuente. Solo cuenta lo que usa la corrida (sin ruido ni repetidos, con las fuentes que siguen en la
configuración), así que también cambia cuando se agregan o sacan fuentes. X no está en la muestra.

Uso (con data/ bajada; ver CLAUDE.md):
    python herramientas/informe_representacion.py DESDE HASTA [salida.json]
    python herramientas/informe_representacion.py 2026-12-04 2026-12-27
"""
from __future__ import annotations

import datetime as dt
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from afluentes.comun import DATOS, articulos_recientes, leer_json, nichos  # noqa: E402


def efectivas(conteos: list[int]) -> float:
    total = sum(conteos)
    return round(1 / sum((c / total) ** 2 for c in conteos), 1) if total else 0.0


def informe(desde: dt.date, hasta: dt.date) -> dict:
    dias = (hasta - desde).days + 1
    arts = [a for a in articulos_recientes(dias, hasta) if a["fecha"] >= desde.isoformat()]
    config = nichos()
    salud = leer_json(DATOS / "estado" / "salud_fuentes.json", {})
    total = len(arts)
    n_fuentes = sum(len(n.get("fuentes") or []) for n in config.values())
    por_nicho = defaultdict(Counter)
    canales_nicho = defaultdict(Counter)
    for a in arts:
        por_nicho[a["nicho"]][a["fuente"]] += 1
        canales_nicho[a["nicho"]][a.get("canal") or "?"] += 1
    nichos_salida = []
    for nid, n in config.items():
        fuentes = [f["nombre"] for f in n.get("fuentes") or []]
        c = por_nicho.get(nid, Counter())
        pubs = sum(c.values())
        top = c.most_common(3)
        ig = [f for f in n.get("fuentes") or [] if f.get("instagram")]
        revisado = [salud.get(f["nombre"], {}).get("canales", {}).get("instagram", {}).get("revisado") for f in ig]
        atraso = [(dt.date.today() - dt.date.fromisoformat(r)).days for r in revisado if r]
        nichos_salida.append({
            "id": nid, "nombre": n.get("nombre", nid), "grupo": n.get("grupo", ""),
            "fuentes": len(fuentes), "activas": sum(1 for f in fuentes if c.get(f)),
            "publicaciones": pubs, "parte_publicaciones": round(100 * pubs / total, 1) if total else 0,
            "parte_fuentes": round(100 * len(fuentes) / n_fuentes, 1) if n_fuentes else 0,
            "fuente_principal": top[0][0] if top else None,
            "parte_principal": round(100 * top[0][1] / pubs, 1) if pubs else 0,
            "tres_principales": [{"fuente": f, "pct": round(100 * k / pubs, 1)} for f, k in top],
            "fuentes_efectivas": efectivas(list(c.values())),
            "silenciosas": sorted(f for f in fuentes if not c.get(f)),
            "canales": dict(canales_nicho.get(nid, Counter()).most_common()),
            "instagram_cuentas": len(ig),
            # Días desde que se leyó cada cuenta, al día en que se corre el informe (no a lo largo del mes).
            "instagram_dias_desde_revision": {"mediana": statistics.median(atraso), "max": max(atraso)} if atraso else None,
            "instagram_sin_leer": len(ig) - len(atraso),
        })
    nichos_salida.sort(key=lambda x: -x["publicaciones"])
    por_dia = Counter(a["fecha"] for a in arts)
    por_dia_canal = defaultdict(Counter)
    for a in arts:
        por_dia_canal[a["fecha"]][a.get("canal") or "?"] += 1
    regiones = Counter(a.get("region") for a in arts if a.get("region"))
    return {
        "desde": desde.isoformat(), "hasta": hasta.isoformat(), "publicaciones": total,
        "fuentes_configuradas": n_fuentes, "fuentes_activas": len({a["fuente"] for a in arts}),
        "por_canal": dict(Counter(a.get("canal") or "?" for a in arts).most_common()),
        "por_dia": {d: {"total": por_dia[d], **dict(por_dia_canal[d])} for d in sorted(por_dia)},
        "nichos": nichos_salida,
        "medios_regionales_por_region": dict(regiones.most_common()),
        "instagram_cola": (leer_json(DATOS / "estado" / "fuentes.json", {}).get("instagram") or {}),
        "sin_region": total - sum(regiones.values()),
        "fuera_de_la_muestra": ["X (Twitter): no se recolecta", "TikTok y Facebook: no se recolectan",
                                "radio y TV en vivo: solo lo que publican en web, YouTube o Instagram"],
    }


def main() -> None:
    desde, hasta = (dt.date.fromisoformat(x) for x in sys.argv[1:3])
    datos = informe(desde, hasta)
    texto = json.dumps(datos, ensure_ascii=False, indent=1)
    if len(sys.argv) > 3:
        Path(sys.argv[3]).write_text(texto + "\n", encoding="utf-8")
    else:
        print(texto)


if __name__ == "__main__":
    main()
