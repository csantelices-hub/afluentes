"""Agrupa titulares parecidos en narrativas.

Cada narrativa es un grupo de titulares de la semana que hablan de lo mismo.
Se usa TF-IDF (qué palabras distinguen a cada titular) y un agrupamiento
jerárquico por similitud. No usa IA: es barato, rápido y reproducible.
"""
from __future__ import annotations

import datetime as dt
import hashlib
from collections import Counter

import numpy as np
from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .comun import ajustes, articulos_recientes, hoy, normalizar, representativo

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
he vs tv hd ok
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


def agrupar(articulos: list[dict], umbral: float = 0.7, min_fuentes: int = 3, fusion: float = 0.75,
            max_df: float = 0.15):
    """Devuelve (narrativas, vectorizador). Cada narrativa trae sus titulares."""
    if len(articulos) < 5:
        return [], None
    textos = [_limpiar(a["titulo"]) for a in articulos]
    # Desde 2 caracteres, para no perder siglas como PS, TC o UC (las palabras cortas comunes están en PARADAS).
    vec = TfidfVectorizer(stop_words=sorted(PARADAS), ngram_range=(1, 2), min_df=2, max_df=max_df,
                          token_pattern=r"(?u)\b[a-zñ0-9][a-zñ0-9]{1,}\b", sublinear_tf=True)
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
        firma = hashlib.sha1("|".join(sorted(top[:6])).encode()).hexdigest()[:12]
        narrativas.append({"id": firma, "palabras": top, "central": central, "centro": centro, "articulos": arts, "_vec": vec})
    narrativas.sort(key=lambda n: len({a["fuente"] for a in n["articulos"]}), reverse=True)
    return narrativas, vec


def revectorizar(n: dict) -> None:
    """Para un grupo que juntó noticias de temas distintos: un vocabulario propio con todos sus titulares
    (el del tema más grande no conoce las palabras de los otros)."""
    textos = [_limpiar(a["titulo"]) for a in n["articulos"]]
    try:
        vec = TfidfVectorizer(stop_words=sorted(PARADAS), ngram_range=(1, 2), min_df=1,
                              token_pattern=r"(?u)\b[a-zñ0-9][a-zñ0-9]{1,}\b", sublinear_tf=True)
        X = vec.fit_transform(textos)
    except ValueError:
        return
    n["_vec"] = vec
    n["centro"] = np.asarray(X.mean(axis=0)).ravel()


def semana_anterior(narrativas: list[dict], previos: list[dict], umbral: float = 0.3) -> None:
    """Agrega a cada narrativa los titulares parecidos de la semana anterior (para la trayectoria).

    Cada narrativa se compara con su propio vectorizador (el de su tema de agenda)."""
    for n in narrativas:
        n["articulos_previos"] = []
        # El centro se calcula con lo que quedó en el grupo (después de la limpieza de la IA, si ya se hizo).
        if n.get("_vec") is not None and n.get("articulos"):
            n["centro"] = np.asarray(n["_vec"].transform([_limpiar(a["titulo"]) for a in n["articulos"]]).mean(axis=0)).ravel()
    if not previos or not narrativas:
        return
    por_vec: dict[int, list[dict]] = {}
    for n in narrativas:
        por_vec.setdefault(id(n["_vec"]), []).append(n)
    for grupo in por_vec.values():
        vec = grupo[0]["_vec"]
        tema = grupo[0].get("tema")
        candidatos = [a for a in previos if tema is None or a.get("tema", "otros") == tema]
        if not candidatos:
            continue
        Xp = vec.transform([_limpiar(a["titulo"]) for a in candidatos])
        C = np.vstack([n["centro"] for n in grupo])
        sims = cosine_similarity(Xp, C)
        for i, fila in enumerate(sims):
            j = int(fila.argmax())
            if fila[j] >= umbral:
                grupo[j]["articulos_previos"].append(candidatos[i])


def detectar(hasta: dt.date | None = None, arts: list[dict] | None = None, previos: list[dict] | None = None) -> list[dict]:
    """Narrativas de la semana.

    Si las publicaciones ya traen su tema de agenda (a["tema"]), se agrupan dentro de cada tema:
    así una noticia de seguridad no se mezcla con una de deporte que comparte palabras, y cada tema
    tiene su propio vocabulario (las palabras comunes de un tema, como «carabineros» en seguridad,
    pesan menos que las que distinguen a cada noticia).
    """
    cfg = ajustes()
    hasta = hasta or hoy()
    dias = cfg["ventana_dias"]
    arts = arts if arts is not None else articulos_recientes(dias, hasta)
    if previos is None:
        previos = articulos_recientes(dias, hasta - dt.timedelta(days=dias))
    umbral, fusion = cfg.get("umbral_agrupacion", 0.7), cfg.get("umbral_fusion", 0.75)
    if not any("tema" in a for a in arts):
        narrativas, _ = agrupar(arts, umbral=umbral, fusion=fusion)
    else:
        # Temas vecinos se agrupan juntos (agrupar_temas_juntos en ajustes): una misma noticia, como Los Bronces, cae
        # a veces en «medio ambiente» y a veces en «energía y minería», y agrupada por separado quedaba partida en
        # varios grupos (4 el 22-dic-2026). Cada narrativa queda con el tema de la mayoría de sus publicaciones.
        familia = {t: "+".join(g) for g in cfg.get("agrupar_temas_juntos") or [] for t in g}
        grupos: dict[str, list[dict]] = {}
        for a in arts:
            t = a.get("tema", "otros")
            grupos.setdefault(familia.get(t, t), []).append(a)
        narrativas = []
        for clave, sub in grupos.items():
            if len(sub) < 15:
                continue
            # Dentro de un tema, la palabra que define una noticia grande puede estar en más del 15 % de los
            # titulares del tema (pasó con «maximiliano»): el tope se sube para no borrarla.
            ns, _ = agrupar(sub, umbral=umbral, fusion=fusion, max_df=cfg.get("max_df_tema", 0.35))
            for n in ns:
                tema = Counter(a.get("tema", "otros") for a in n["articulos"]).most_common(1)[0][0] if "+" in clave else clave
                n["tema"] = tema
                n["id"] = f"{tema[:4]}-{n['id']}"
            narrativas += ns
        narrativas.sort(key=lambda n: len({a["fuente"] for a in n["articulos"]}), reverse=True)
    semana_anterior(narrativas, previos)
    return narrativas


def dividir_grandes(narrativas: list[dict], previos: list[dict], registro: list | None = None) -> list[dict]:
    """Separa por hecho los grupos gigantes, antes de que los revise la IA (decisión de Cata, 28-dic-2026).

    Cuando un caso domina la semana, las palabras del caso («Anglo American», «Mapocho») pesan tanto que el
    agrupamiento junta todos sus hechos en un solo grupo (178 fuentes el 28-dic). La IA lo aceptaba como una sola
    narrativa y la querella, la imputación y las renuncias quedaban escondidas adentro. Agrupado de nuevo con su
    propio vocabulario, esas palabras pasan a ser comunes y los hechos se separan (verificado el 28-dic: querella 22
    fuentes, disculpas del CEO 12, medidas cautelares 11). Los subgrupos de 3 fuentes o más reemplazan al grupo; el
    caso los vuelve a agrupar en el tablero."""
    cfg = ajustes()
    desde = cfg.get("dividir_grupos_desde", 40)
    salida = []
    for n in narrativas:
        fuentes = len({a["fuente"] for a in n["articulos"]})
        if fuentes < desde:
            salida.append(n)
            continue
        sub, _ = agrupar(n["articulos"], umbral=cfg.get("umbral_agrupacion", 0.7), fusion=cfg.get("umbral_fusion", 0.75),
                         max_df=cfg.get("max_df_tema", 0.35))
        if len(sub) < 2:
            salida.append(n)
            continue
        for x in sub:
            x["tema"] = Counter(a.get("tema", "otros") for a in x["articulos"]).most_common(1)[0][0]
            x["id"] = f"{x['tema'][:4]}-{x['id']}"
            x["de_grupo_grande"] = n["id"]
        semana_anterior(sub, previos)
        salida += sub
        if registro is not None:
            registro.append({"grupo": representativo(n), "fuentes": fuentes, "subgrupos": len(sub),
                             "mayores": [representativo(x, 90) for x in sub[:5]]})
    salida.sort(key=lambda n: len({a["fuente"] for a in n["articulos"]}), reverse=True)
    return salida


def reagrupar(sobrantes: list[dict], previos: list[dict]) -> list[dict]:
    """Agrupa entre sí los titulares que la IA sacó de los grupos revisados: si forman un grupo de 3 fuentes o más,
    es una narrativa candidata más (una noticia chica que había quedado dentro de una grande)."""
    cfg = ajustes()
    vistos, unicos = set(), []
    for a in sobrantes:
        k = a.get("enlace") or (a.get("fuente"), a.get("titulo"))
        if k not in vistos:
            vistos.add(k)
            unicos.append(a)
    # Con pocos titulares, el tope de frecuencia borraría justo las palabras de la noticia rescatada.
    ns, _ = agrupar(unicos, umbral=cfg.get("umbral_agrupacion", 0.7), fusion=cfg.get("umbral_fusion", 0.75),
                    max_df=cfg.get("max_df_tema", 0.35) if len(unicos) >= 60 else 0.9)
    for n in ns:
        n["tema"] = Counter(a.get("tema", "otros") for a in n["articulos"]).most_common(1)[0][0]
        n["id"] = f"{n['tema'][:4]}-{n['id']}"
    semana_anterior(ns, previos)
    return ns


def candidatas(narrativas: list[dict], cuantas: int, topes: dict | None = None, tope: int = 3,
               usados: dict | None = None) -> list[dict]:
    """Elige las narrativas a revisar, de mayor a menor número de fuentes, con un máximo por tema
    para que el tema residual («otros») o el deporte no copen la lista. `usados`: cupos ya ocupados por tema."""
    topes = topes or {}
    elegidas, por_tema = [], dict(usados or {})
    for n in narrativas:
        t = n.get("tema")
        if por_tema.get(t, 0) >= topes.get(t, tope):
            continue
        por_tema[t] = por_tema.get(t, 0) + 1
        elegidas.append(n)
        if len(elegidas) >= cuantas:
            break
    return elegidas
