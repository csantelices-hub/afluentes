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

from .comun import sesion, DATOS, ajustes, escribir_json, hoy, leer_json, log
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

    uso = 0  # % del tope de consultas usado, según las cabeceras que manda Meta

    def _anotar_uso(self, r) -> None:
        """Meta informa en cada respuesta qué porcentaje del tope lleva la app (X-App-Usage)
        y la cuenta (X-Business-Use-Case-Usage). Se guarda el mayor."""
        import json as _json
        vals = []
        for cab in ("X-App-Usage", "X-Business-Use-Case-Usage"):
            try:
                d = _json.loads(r.headers.get(cab) or "{}")
            except ValueError:
                continue
            for v in (d.values() if cab == "X-Business-Use-Case-Usage" else [d]):
                for x in (v if isinstance(v, list) else [v]):
                    vals += [x.get(k, 0) for k in ("call_count", "total_cputime", "total_time") if isinstance(x, dict)]
        if vals:
            self.uso = max(vals)

    def get(self, ruta: str, **params) -> dict:
        params["access_token"] = self.token
        try:
            r = sesion().get(f"{self.base}/{ruta}", params=params, timeout=30)
            self._anotar_uso(r)
            datos = r.json()
        except (requests.RequestException, ValueError) as exc:
            # El mensaje original trae la dirección con el token: se descarta y queda solo el tipo de error.
            raise RuntimeError(f"no hubo respuesta válida de Meta ({type(exc).__name__})") from None
        if "error" in datos:
            err = datos["error"]
            raise RuntimeError(limpiar(f"{err.get('code')}: {err.get('message', '')[:160]}"))
        return datos


def _texto(caption: str | None) -> str:
    """Primera línea con texto, sin menciones a cuentas, para agrupar como si fuera un titular.
    (Antes se tomaba solo la primera línea: si traía solo una mención o un emoji suelto, el post se perdía.)"""
    for linea in (caption or "").split("\n"):
        t = re.sub(r"@\w[\w.]*", "", linea)
        t = re.sub(r"\s+", " ", t).strip()
        if sum(1 for w in t.split() if any(c.isalnum() for c in w)) >= 2:
            return t[:220]
    return ""


LIMITE_META = re.compile(r"^(4|17|32|613|80001|80002|80008):")
USO_MAXIMO = 85  # % del tope: al llegar aquí se para, para no quedar bloqueados


# Cada cuántos días se revisa una cuenta, según hace cuánto publicó por última vez (días: intervalo).
INTERVALOS = ((14, 0), (60, 4), (None, 7))


def toca_revisar(c: dict, cuenta: str, fecha: dt.date | None = None) -> bool:
    """Si corresponde consultar esta cuenta hoy. Las que publicaron en las últimas 2 semanas, siempre (el orden por
    última revisión las turna); las que no publican hace 2 semanas a 2 meses, cada 4 días; las demás, cada 7.
    Una cuenta nueva, o cuyo nombre cambió, se revisa de inmediato."""
    fecha = fecha or hoy()
    revisado = c.get("revisado")
    if not revisado or c.get("cuenta") != cuenta:
        return True
    ultima = (c.get("diagnostico") or {}).get("mas_reciente") or c.get("ultimo_dato")
    edad = (fecha - dt.date.fromisoformat(ultima)).days if ultima else 10_000
    intervalo = next(d for limite, d in INTERVALOS if limite is None or edad <= limite)
    return (fecha - dt.date.fromisoformat(revisado)).days >= intervalo


def posts_a_pedir(c: dict) -> int:
    """Cuántos posts pedirle a una cuenta. Meta entrega los más recientes; con 25, los medios que publican decenas al
    día perdían la mayor parte (31 cuentas el 23-dic-2026). Si la última lectura vino cortada (todo lo entregado era
    más nuevo que el límite) o la cuenta sigue publicando más de 25 entre lecturas, se piden 50."""
    d = c.get("diagnostico") or {}
    pedidas = d.get("pedidas", 25)
    cortada = (d.get("entregadas", 0) >= pedidas and d.get("mas_antigua") and d.get("limite")
               and d["mas_antigua"] > d["limite"])
    return 50 if cortada or (pedidas == 50 and d.get("entregadas", 0) - d.get("viejas", 0) > 25) else 25


def referentes(dias: int = 2, g: Graph | None = None) -> dict:
    """Lee las cuentas de referentes con Business Discovery, dentro del tope de la API.

    Meta permite pocas consultas por hora (en esta cuenta, unas 90). Cada corrida gasta como máximo
    `instagram_consultas_por_corrida`, empieza por las cuentas revisadas hace más tiempo y se detiene
    si Meta avisa que se acerca al tope. Así las cuentas se turnan entre corridas y a cada una se le
    piden las publicaciones desde su última revisión (hasta 10 días). Las cuentas que no se pueden leer
    (personales o inexistentes) se dejan de consultar por 14 días."""
    g = g or Graph()
    salud = leer_json(SALUD, {})
    todo, caidas = [], []
    hoy_iso = hoy().isoformat()
    canal = lambda f: salud.get(f["nombre"], {}).get("canales", {}).get("instagram", {})
    cuentas = [(nid, f) for nid, f in todas_las_fuentes() if f.get("instagram")]
    pausadas = [x for x in cuentas if (canal(x[1]).get("pausa_hasta") or "") > hoy_iso
                and canal(x[1]).get("cuenta") == x[1]["instagram"]]
    cuentas = [x for x in cuentas if x not in pausadas]
    # Las cuentas que no publican hace tiempo se revisan menos seguido: así el cupo de Meta (~90 consultas por hora)
    # rinde para las que sí publican, que antes se revisaban cada 3 a 4 días.
    al_dia = [x for x in cuentas if not toca_revisar(canal(x[1]), x[1]["instagram"])]
    cuentas = [x for x in cuentas if x not in al_dia]
    cuentas.sort(key=lambda x: canal(x[1]).get("revisado") or "")
    presupuesto = ajustes().get("instagram_consultas_por_corrida", 80)
    usadas, parada = 0, None
    for nid, f in cuentas:
        if usadas >= presupuesto:
            parada = f"presupuesto de {presupuesto} consultas"
            break
        if g.uso >= USO_MAXIMO:
            parada = f"Meta informa {g.uso}% del tope usado"
            break
        cuenta = f["instagram"]
        ultima = canal(f).get("revisado") or ""
        # Primera vez (o sin datos todavía): 10 días hacia atrás, para no perder cuentas que publican poco.
        desde = max(ultima, (hoy() - dt.timedelta(days=10)).isoformat()) if ultima else (hoy() - dt.timedelta(days=10)).isoformat()
        limite = min(desde, (hoy() - dt.timedelta(days=dias)).isoformat())
        usadas += 1
        pedidas = posts_a_pedir(canal(f))
        try:
            try:
                d = g.get(g.yo, fields=f"business_discovery.username({cuenta}){{followers_count,media.limit({pedidas}){{{CAMPOS_MEDIA}}}}}")
            except RuntimeError as exc:
                if pedidas == 25 or not str(exc).startswith("100:"):
                    raise
                pedidas = 25  # si Meta no aceptara 50, se vuelve a 25
                d = g.get(g.yo, fields=f"business_discovery.username({cuenta}){{followers_count,media.limit(25){{{CAMPOS_MEDIA}}}}}")
            bd = d["business_discovery"]
            items = []
            medios = (bd.get("media") or {}).get("data", [])
            fechas = sorted(m["timestamp"][:10] for m in medios if m.get("timestamp"))
            diag = {"entregadas": len(medios), "pedidas": pedidas, "viejas": 0, "sin_texto": 0, "sin_media": "media" not in bd,
                    "limite": limite, "mas_reciente": fechas[-1] if fechas else None, "mas_antigua": fechas[0] if fechas else None}
            for m in medios:
                fecha = m["timestamp"][:10]
                texto = _texto(m.get("caption"))
                if fecha < limite:
                    diag["viejas"] += 1
                    continue
                if not texto:
                    diag["sin_texto"] += 1
                    continue
                items.append({"titulo": texto, "enlace": m.get("permalink", ""), "fecha": fecha,
                              # Si la cuenta oculta los «me gusta», Meta no manda el campo: es «sin dato», no cero.
                              "interacciones": (None if m.get("like_count") is None
                                                else m["like_count"] + (m.get("comments_count") or 0)),
                              "seguidores_fuente": bd.get("followers_count")})
            anotar_salud(salud, f, nid, "instagram", len(items))
            salud[f["nombre"]]["canales"]["instagram"]["diagnostico"] = diag  # por qué trajo lo que trajo
            salud[f["nombre"]]["canales"]["instagram"]["cuenta"] = cuenta  # si cambia la cuenta, se revisa de inmediato
            salud[f["nombre"]]["canales"]["instagram"].pop("pausa_hasta", None)  # se leyó bien: ya no está en pausa
            todo += con_fuente(items, nid, f, "instagram")
        except Exception as exc:
            msg = limpiar(exc)
            if LIMITE_META.match(msg):
                parada = f"Meta cortó por tope ({msg[:60]})"
                break  # no se anota como error de la cuenta: se retoma en la próxima corrida
            log.warning("Instagram de %s (@%s): %s", f["nombre"], cuenta, msg)
            anotar_salud(salud, f, nid, "instagram", 0, msg[:200])
            if msg.startswith("110:") or "does not exist" in msg or "cannot be found" in msg:
                c = salud.setdefault(f["nombre"], {}).setdefault("canales", {}).setdefault("instagram", {})
                c["pausa_hasta"] = (hoy() + dt.timedelta(days=14)).isoformat()
                c["cuenta"] = cuenta
            caidas.append({"fuente": f["nombre"], "nicho": nid, "canal": "instagram", "motivo": "error"})
        time.sleep(1)
    pendientes = len(cuentas) - usadas + (1 if parada and parada.startswith("Meta cortó") else 0)
    if parada:
        log.info("Instagram: se detiene (%s). %s cuentas quedan para la próxima corrida.", parada, max(pendientes, 0))
    nuevos = guardar(todo)
    escribir_json(SALUD, salud)
    estado = leer_json(DATOS / "estado" / "fuentes.json", {"fuentes_sin_datos": []})
    estado["fuentes_sin_datos"] = [c for c in estado.get("fuentes_sin_datos", []) if c.get("canal") != "instagram"] + caidas
    estado["instagram"] = {"publicaciones": nuevos, "cuentas_con_error": len(caidas), "consultas": usadas,
                           "pendientes": max(pendientes, 0), "en_pausa": len(pausadas), "parada": parada}
    escribir_json(DATOS / "estado" / "fuentes.json", estado)
    estado["instagram"]["al_dia"] = len(al_dia)
    escribir_json(DATOS / "estado" / "fuentes.json", estado)
    log.info("Instagram referentes: %s publicaciones nuevas · %s consultas · %s cuentas con error · %s en pausa · "
             "%s inactivas que no tocaba revisar", nuevos, usadas, len(caidas), len(pausadas), len(al_dia))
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
    Si no hay token, o si `instagram_activo: false`, no hace nada y lo informa."""
    if not ajustes().get("instagram_activo", True):
        log.info("Instagram: pausado (instagram_activo: false en config/ajustes.yaml)")
        return {"activo": False, "motivo": "pausado"}
    try:
        g = Graph()
    except SinToken as exc:
        log.info("Instagram: %s", exc)
        return {"activo": False, "motivo": "sin_token"}
    res = {"activo": True}
    try:  # cuándo vence el token (0 = no vence): para avisar con tiempo
        info = g.get("debug_token", input_token=g.token).get("data") or {}
        vence = info.get("expires_at") or 0
        if vence:
            res["token_vence"] = dt.datetime.fromtimestamp(vence, dt.timezone.utc).date().isoformat()
        # Meta además corta el acceso a los datos en otra fecha, aunque el token no venza: también se vigila.
        acceso = info.get("data_access_expires_at") or 0
        if acceso:
            res["acceso_vence"] = dt.datetime.fromtimestamp(acceso, dt.timezone.utc).date().isoformat()
    except Exception as exc:
        log.info("Instagram: no se pudo revisar el vencimiento del token (%s)", limpiar(exc)[:80])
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


if __name__ == "__main__":
    # Corrida solo de Instagram (workflow «Instagram»): suma una tanda de cuentas entre corridas diarias.
    try:
        if ajustes().get("instagram_activo", True):
            referentes()
        else:
            log.info("Instagram: pausado (instagram_activo: false en config/ajustes.yaml)")
    except SinToken as exc:
        log.info("Instagram: %s", exc)
