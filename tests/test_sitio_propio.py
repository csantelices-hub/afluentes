"""El respaldo que lee el feed o el sitemap del propio sitio (sin red: respuestas simuladas)."""
import datetime as dt

import pytest

from afluentes import sitio_propio as sp

HOY = dt.date.today().isoformat()
RSS = f"""<?xml version="1.0"?><rss version="2.0"><channel><title>X</title>
<item><title>Una columna sobre el agua en el valle</title><link>https://ong.cl/columna</link>
<pubDate>{dt.date.today().strftime('%a, %d %b %Y')} 10:00:00 +0000</pubDate></item>
<item><title>Nota vieja de hace tiempo atrás</title><link>https://ong.cl/vieja</link>
<pubDate>Mon, 01 Jan 2024 10:00:00 +0000</pubDate></item></channel></rss>"""
SITEMAP = f"""<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://blog.cl/</loc><lastmod>{HOY}</lastmod></url>
<url><loc>https://blog.cl/2026/opinion-sobre-la-reforma</loc><lastmod>{HOY}</lastmod></url>
<url><loc>https://blog.cl/antigua</loc><lastmod>2020-01-01</lastmod></url></urlset>"""
PAGINA = '<html><head><meta property="og:title" content="Opinión sobre la reforma de pensiones | Blog"></head></html>'


class R:
    def __init__(self, texto, status=200, url=""):
        self.text, self.content, self.status_code, self.url = texto, texto.encode(), status, url

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


@pytest.fixture()
def web(monkeypatch):
    paginas = {}
    monkeypatch.setattr(sp, "_get", lambda url, timeout=20: R(paginas.get(url, ""), 200 if url in paginas else 404, url))
    return paginas


def test_feed_declarado_en_portada(web):
    web["https://ong.cl"] = '<link rel="alternate" type="application/rss+xml" href="/feed/">'
    web["https://ong.cl/feed/"] = RSS
    items, memoria = sp.leer("ong.cl", 2, None)
    assert memoria["feed"] == "https://ong.cl/feed/"
    assert [i["titulo"] for i in items] == ["Una columna sobre el agua en el valle"]


def test_sitemap_con_titulo_de_pagina(web):
    web["https://blog.cl"] = "<html></html>"
    web["https://blog.cl/sitemap.xml"] = SITEMAP
    web["https://blog.cl/2026/opinion-sobre-la-reforma"] = PAGINA
    items, memoria = sp.leer("blog.cl", 2, None)
    assert memoria["sitemap"] == "https://blog.cl/sitemap.xml"
    assert [i["titulo"] for i in items] == ["Opinión sobre la reforma de pensiones"]


def test_sin_nada_no_se_rebusca_por_14_dias(web, monkeypatch):
    web["https://nada.cl"] = "<html></html>"
    _, memoria = sp.leer("nada.cl", 2, None)
    assert memoria == {"buscado": HOY}
    monkeypatch.setattr(sp, "descubrir", lambda d: pytest.fail("no debía volver a buscar"))
    assert sp.leer("nada.cl", 2, memoria) == ([], memoria)
