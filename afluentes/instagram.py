"""Instagram, a través de la cuenta profesional de @siguealchungungo.

Con un token de la API de Instagram (secretos IG_TOKEN e IG_USER_ID) hace dos cosas:

1. Referentes: lee las publicaciones recientes de las cuentas públicas de empresa
   o creador que están en las canastas (campo `instagram` en config/nichos.yaml)
   con "Business Discovery". Guarda el texto inicial, el enlace y los conteos de
   "me gusta" y comentarios. Esas publicaciones entran a las narrativas igual que
   los titulares y suman interacción.
2. Cuenta propia (solo si `cuenta_propia: true` en config/ajustes.yaml): alcance,
   interacción, seguidores por edad y género (agregados, como los entrega Instagram)
   y qué publicaciones funcionaron mejor. Viene apagada porque el repositorio y el
   dashboard son públicos.

Nunca guarda quién comentó o dio "me gusta". La búsqueda por hashtag queda para
después: Meta exige una revisión de la app para habilitarla.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import time

import requests

from .comun import DATOS, ajustes, escribir_json, hoy, leer_json, log
from .recolectar_medios import anotar_salud, con_fuente, guardar, todas_las_fuentes, SALUD

CAMPOS_MEDIA = "caption,like_count,comments_count,timestamp,permalink,media_type,media_product_type"


class SinToken(Exception):
    pass


def limpiar(texto: str) -> str:
    """Borra el token de cualquier mensaje antes de guardarlo o mostrarlo.

    Los errores de conexión de `requests` incluyen la dirección completa de la consulta,
    y esa dirección lleva el token. Los archivos de data/ se suben a un repositorio público.
    """
    texto = re.sub(r"access_token=[^&\s'\"]+", "access_token=***", str(texto))
    token = os.environ.get("IG_TOKEN")
    return texto.replace(token, "***") if token else texto


class Graph:
    def __init__(self):
        self.token = os.environ.get("IG_TOKEN")
        self.yo = os.environ.get("IG_USER_ID")
        if not (self.token and self.yo):
            raise SinToken("faltan los secretos IG_TOKEN e IG_USER_ID")
        self.base = f"https://graph.facebook.com/{ajustes().get('version_graph', 'v23.0')}"

    def get(self, ruta: str, **params) -> dict:
        params["access_token"] = self.token
        try:
            r = requests.get(f"{self.base}/{ruta}", params=params, timeout=30)
            datos = r.json()
        except (requests.RequestException, ValueError) as exc:
            # El mensaje original trae la dirección con el token: se descarta y queda solo el tipo de error.
            raise RuntimeError(f"no hubo respuesta válida de Meta ({type(exc).__name__})") from None
        if "error" in datos:
            err = datos["error"]
            raise RuntimeError(limpiar(f"{err.get('code')}: {err.get('message', '')[:160]}"))
        return datos


def _texto(caption: str | None) -> str:
    """Primera parte del texto, sin menciones a cuentas, para agrupar como si fuera un titular."""
    t = (caption or "").strip().split("\n")[0]
    t = re.sub(r"@\w[\w.]*", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:220]


def referentes(dias: int = 2, g: Graph | None = None) -> dict:
    g = g or Graph()
    salud = leer_json(SALUD, {})
    todo, caidas = [], []
    # Meta permite ~200 consultas por hora: cada día se revisan primero las cuentas revisadas hace más tiempo,
    # y a cada una se le piden las publicaciones desde su última revisión.
    cuentas = [(nid, f) for nid, f in todas_las_fuentes() if f.get("instagram")]
    revisado = lambda f: salud.get(f["nombre"], {}).get("canales", {}).get("instagram", {}).get("revisado") or ""
    cuentas.sort(key=lambda x: revisado(x[1]))
    for nid, f in cuentas[: ajustes().get("instagram_max_cuentas", 150)]:
        cuenta = f["instagram"]
        ultima = revisado(f)
        desde = max(ultima, (hoy() - dt.timedelta(days=7)).isoformat()) if ultima else (hoy() - dt.timedelta(days=dias)).isoformat()
        limite = min(desde, (hoy() - dt.timedelta(days=dias)).isoformat())
        try:
            d = g.get(g.yo, fields=f"business_discovery.username({cuenta}){{followers_count,media.limit(25){{{CAMPOS_MEDIA}}}}}")
            bd = d["business_discovery"]
            items = []
            for m in (bd.get("media") or {}).get("data", []):
                fecha = m["timestamp"][:10]
                texto = _texto(m.get("caption"))
                if fecha < limite or not texto:
                    continue
                items.append({"titulo": texto, "enlace": m.get("permalink", ""), "fecha": fecha,
                              "interacciones": (m.get("like_count") or 0) + (m.get("comments_count") or 0),
                              "seguidores_fuente": bd.get("followers_count")})
            anotar_salud(salud, f, nid, "instagram", len(items))
            todo += con_fuente(items, nid, f, "instagram")
        except Exception as exc:
            log.warning("Instagram de %s (@%s): %s", f["nombre"], cuenta, limpiar(exc))
            anotar_salud(salud, f, nid, "instagram", 0, limpiar(exc)[:200])
            caidas.append({"fuente": f["nombre"], "nicho": nid, "canal": "instagram", "motivo": "error"})
        time.sleep(1)
    nuevos = guardar(todo)
    escribir_json(SALUD, salud)
    estado = leer_json(DATOS / "estado" / "fuentes.json", {"fuentes_sin_datos": []})
    estado["fuentes_sin_datos"] = [c for c in estado.get("fuentes_sin_datos", []) if c.get("canal") != "instagram"] + caidas
    estado["instagram"] = {"publicaciones": nuevos, "cuentas_con_error": len(caidas)}
    escribir_json(DATOS / "estado" / "fuentes.json", estado)
    log.info("Instagram referentes: %s publicaciones nuevas, %s cuentas con error", nuevos, len(caidas))
    return estado


def _total(g: Graph, metrica: str, desde: int, hasta: int) -> int | None:
    try:
        d = g.get(f"{g.yo}/insights", metric=metrica, period="day", metric_type="total_value", since=desde, until=hasta)
        return d["data"][0]["total_value"]["value"]
    except Exception as exc:
        log.warning("Insight %s: %s", metrica, limpiar(exc))
        return None


def _demografia(g: Graph, corte: str) -> dict[str, int]:
    try:
        d = g.get(f"{g.yo}/insights", metric="follower_demographics", period="lifetime",
                  metric_type="total_value", breakdown=corte)
        res = d["data"][0]["total_value"]["breakdowns"][0]["results"]
        return {r["dimension_values"][0]: r["value"] for r in res}
    except Exception as exc:
        log.warning("Demografía por %s: %s", corte, limpiar(exc))
        return {}


def cuenta_propia(g: Graph | None = None) -> dict:
    g = g or Graph()
    perfil = g.get(g.yo, fields="username,followers_count,media_count")
    ahora = int(time.time())
    semana, previa = (ahora - 7 * 86400, ahora), (ahora - 14 * 86400, ahora - 7 * 86400)
    metricas = {}
    for m in ("reach", "accounts_engaged", "total_interactions", "views"):
        metricas[m] = {"semana": _total(g, m, *semana), "anterior": _total(g, m, *previa)}
    edad, genero = _demografia(g, "age"), _demografia(g, "gender")

    posts = []
    limite = (hoy() - dt.timedelta(days=28)).isoformat()
    for m in g.get(f"{g.yo}/media", fields="id," + CAMPOS_MEDIA, limit=40).get("data", []):
        if m["timestamp"][:10] < limite:
            continue
        p = {"texto": _texto(m.get("caption"))[:140], "enlace": m.get("permalink", ""), "fecha": m["timestamp"][:10],
             "tipo": m.get("media_product_type") or m.get("media_type"),
             "me_gusta": m.get("like_count"), "comentarios": m.get("comments_count"), "caption": m.get("caption") or ""}
        try:
            ins = g.get(f"{m['id']}/insights", metric="reach,saved,shares,total_interactions")
            p.update({x["name"]: (x.get("values") or [{}])[0].get("value", x.get("total_value", {}).get("value")) for x in ins["data"]})
        except Exception as exc:
            log.warning("Insights de una publicación propia: %s", limpiar(exc))
        posts.append(p)
    salida = {"fecha": hoy().isoformat(), "usuario": perfil.get("username"), "seguidores": perfil.get("followers_count"),
              "publicaciones": perfil.get("media_count"), "metricas": metricas, "edad": edad, "genero": genero, "posts": posts}
    escribir_json(DATOS / "instagram" / "propia.json", salida)
    log.info("Cuenta propia: %s publicaciones de las últimas 4 semanas", len(posts))
    return salida


def correr(dias: int = 2) -> dict:
    """Referentes siempre; cuenta propia solo si `cuenta_propia: true` en config/ajustes.yaml.
    Si no hay token, no hace nada y lo informa."""
    try:
        g = Graph()
    except SinToken as exc:
        log.info("Instagram: %s", exc)
        return {"activo": False, "motivo": "sin_token"}
    res = {"activo": True}
    try:
        res["referentes"] = referentes(dias, g)
    except Exception as exc:
        log.warning("Instagram referentes falló: %s", limpiar(exc))
        res["error"] = limpiar(exc)[:200]
    propia = DATOS / "instagram" / "propia.json"
    if ajustes().get("cuenta_propia", False):
        try:
            cuenta_propia(g)
        except Exception as exc:
            log.warning("Instagram cuenta propia falló: %s", limpiar(exc))
            res["error"] = limpiar(exc)[:200]
    elif propia.exists():
        # Las estadísticas internas no se publican: si quedó un archivo de antes, se borra.
        propia.unlink()
    escribir_json(DATOS / "estado" / "instagram.json", {"fecha": hoy().isoformat(), **{k: v for k, v in res.items() if k != "referentes"}})
    return res
