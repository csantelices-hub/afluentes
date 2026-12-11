"""Agrupa titulares parecidos en narrativas.

Cada narrativa es un grupo de titulares de la semana que hablan de lo mismo.
Se usa TF-IDF (qué palabras distinguen a cada titular) y un agrupamiento
jerárquico por similitud. No usa IA: es barato, rápido y reproducible.
"""
from __future__ import annotations

import datetime as dt
import hashlib

import numpy as np
from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .comun import ajustes, articulos_recientes, hoy, normalizar

PARADAS = set(normalizar(p) for p in """
a al algo algun alguna algunas alguno algunos ante antes aqui asi aun aunque bajo bien cada casi como con contra cual cuales
cuando cuanto de del desde donde dos durante e el ella ellas ellos en entre era eran es esa esas ese eso esos esta estan
estas este esto estos fue fueron gran ha habia han hasta hay la las le les lo los mas me mi mientras muy nada ni no nos nuestro
o otra otras otro otros para pero poco por porque que quien quienes se segun ser si sin sobre son su sus tambien tan tanto te
tiene tienen todo todos tras tu un una unas uno unos usted y ya yo
dice dijo asegura afirma revela explica anuncia confirma tras nuevo nueva nuevos nuevas hoy ayer manana semana dia dias ano anos
chile chileno chilena chilenos chilenas pais video fotos foto revisa mira conoce aqui cual como esto asi minuto vivo
presenta presentan inaugura suspende suspenden celebra lanza lanzan cierra cierran abre abren posterga anuncian
llega llegan busca buscan pide piden queda quedan sigue siguen deja dejan hace hacen tener puede pueden debe deben
santiago valparaiso vina concepcion temuco antofagasta arica iquique calama copiapo serena coquimbo rancagua talca chillan
osorno valdivia puerto montt punta arenas coyhaique region regiones metropolitana biobio araucania maule nuble higgins
atacama tarapaca magallanes aysen lagos rios comuna comunas ciudad
lunes martes miercoles jueves viernes sabado domingo enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre
""".split())


def _limpiar(t: str) -> str:
    return normalizar(t)


def _fusionar(grupos: list[list[int]], X, umbral: float) -> list[list[int]]:
    """Segunda pasada: junta grupos cuyos centros se parecen (la misma noticia contada con otras palabras)."""
    candidatos = [g for g in grupos if len(g) >= 2]
    resto = [g for g in grupos if len(g) < 2]
    if len(candidatos) < 2:
        return grupos
    C = np.vstack([np.asarray(X[g].mean(axis=0)).ravel() for g in candidatos])
    et = AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average",
                                 distance_threshold=umbral).fit_predict(C)
    unidos: dict[int, list[int]] = {}
    for g, e in zip(candidatos, et):
        unidos.setdefault(int(e), []).extend(g)
    return list(unidos.values()) + resto


def agrupar(articulos: list[dict], umbral: float = 0.7, min_fuentes: int = 3, fusion: float = 0.75):
    """Devuelve (narrativas, vectorizador). Cada narrativa trae sus titulares."""
    if len(articulos) < 5:
        return [], None
    textos = [_limpiar(a["titulo"]) for a in articulos]
    vec = TfidfVectorizer(stop_words=sorted(PARADAS), ngram_range=(1, 2), min_df=2, max_df=0.15,
                          token_pattern=r"(?u)\b[a-zñ][a-zñ0-9]{2,}\b", sublinear_tf=True)
    try:
        X = vec.fit_transform(textos)
    except ValueError:  # vocabulario vacío
        return [], None
    con_texto = np.asarray(X.sum(axis=1)).ravel() > 0
    idx = np.where(con_texto)[0]
    if len(idx) < 5:
        return [], vec
    modelo = AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average",
                                     distance_threshold=umbral)
    if len(idx) > 2500:  # muchas publicaciones: se reduce a 150 dimensiones para no agotar la memoria
        from sklearn.decomposition import TruncatedSVD
        from sklearn.preprocessing import normalize
        Z = normalize(TruncatedSVD(n_components=150, random_state=0).fit_transform(X[idx])).astype(np.float32)
    else:
        Z = X[idx].toarray()
    etiquetas = modelo.fit_predict(Z)
    grupos: dict[int, list[int]] = {}
    for i, e in zip(idx, etiquetas):
        grupos.setdefault(int(e), []).append(int(i))

    grupos = _fusionar(list(grupos.values()), X, fusion)
    nombres = np.array(vec.get_feature_names_out())
    narrativas = []
    for miembros in grupos:
        arts = [articulos[i] for i in miembros]
        if len({a["fuente"] for a in arts}) < min_fuentes:
            continue
        centro = np.asarray(X[miembros].mean(axis=0)).ravel()
        orden = [k for k in centro.argsort()[::-1][:8] if centro[k] > 0]
        top = [str(nombres[k]) for k in orden]
        sims = cosine_similarity(X[miembros], centro.reshape(1, -1)).ravel()
        # El nombre de la narrativa es el titular más central que sea una frase de verdad (6+ palabras,
        # de un medio o sitio): evita nombrarla con un menú, un hashtag o el nombre de una sección.
        orden_sim = [miembros[int(k)] for k in sims.argsort()[::-1]]
        frases = [i for i in orden_sim if articulos[i].get("canal") in ("google", "rss", "gdelt", "sitio")
                  and len([w for w in articulos[i]["titulo"].split() if any(c.isalnum() for c in w)]) >= 6]
        central = articulos[(frases or orden_sim)[0]]["titulo"]
        firma = hashlib.sha1("|".join(sorted(top[:4])).encode()).hexdigest()[:10]
        narrativas.append({"id": firma, "palabras": top, "central": central, "centro": centro, "articulos": arts})
    narrativas.sort(key=lambda n: len({a["fuente"] for a in n["articulos"]}), reverse=True)
    return narrativas, vec


def semana_anterior(narrativas: list[dict], vec, hasta: dt.date, dias: int, umbral: float = 0.3) -> None:
    """Agrega a cada narrativa los titulares parecidos de la semana anterior (para la trayectoria)."""
    previos = articulos_recientes(dias, hasta - dt.timedelta(days=dias))
    for n in narrativas:
        n["articulos_previos"] = []
    if not previos or vec is None or not narrativas:
        return
    Xp = vec.transform([_limpiar(a["titulo"]) for a in previos])
    C = np.vstack([n["centro"] for n in narrativas])
    sims = cosine_similarity(Xp, C)
    for i, fila in enumerate(sims):
        j = int(fila.argmax())
        if fila[j] >= umbral:
            narrativas[j]["articulos_previos"].append(previos[i])


def detectar(hasta: dt.date | None = None) -> list[dict]:
    cfg = ajustes()
    hasta = hasta or hoy()
    dias = cfg["ventana_dias"]
    arts = articulos_recientes(dias, hasta)
    narrativas, vec = agrupar(arts, umbral=cfg.get("umbral_agrupacion", 0.7), fusion=cfg.get("umbral_fusion", 0.75))
    semana_anterior(narrativas, vec, hasta, dias)
    return narrativas
