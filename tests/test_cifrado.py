import json

from afluentes import comun


def _fila(canal="instagram"):
    return {"titulo": "Texto de prueba", "enlace": "https://www.instagram.com/p/x", "fecha": "2026-12-16",
            "fuente": "F", "nicho": "derecha", "canal": canal}


def test_cifra_y_descifra(tmp_path, monkeypatch):
    monkeypatch.setenv("AFLUENTES_CLAVE", "una frase larga de prueba")
    ruta = tmp_path / "a.jsonl"
    comun.anexar_jsonl(ruta, [_fila(), _fila("google")])
    crudo = ruta.read_text(encoding="utf-8")
    assert "Texto de prueba" in crudo  # la fila de google queda legible
    filas = [json.loads(l) for l in crudo.splitlines()]
    assert "cifrado" in filas[0] and "titulo" not in filas[0] and "enlace" not in filas[0]
    leidas = comun.leer_jsonl(ruta)
    assert leidas[0]["titulo"] == "Texto de prueba" and leidas[0]["enlace"].endswith("/p/x")


def test_sin_clave_en_github_no_guarda_instagram(tmp_path, monkeypatch):
    monkeypatch.delenv("AFLUENTES_CLAVE", raising=False)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    ruta = tmp_path / "a.jsonl"
    comun.anexar_jsonl(ruta, [_fila()])
    assert ruta.read_text(encoding="utf-8") == ""


def test_sin_clave_al_leer_queda_sin_texto(tmp_path, monkeypatch):
    monkeypatch.setenv("AFLUENTES_CLAVE", "otra frase")
    ruta = tmp_path / "a.jsonl"
    comun.anexar_jsonl(ruta, [_fila()])
    monkeypatch.delenv("AFLUENTES_CLAVE")
    assert comun.leer_jsonl(ruta)[0]["titulo"] == ""


def test_cifrar_guardados(tmp_path, monkeypatch):
    monkeypatch.setattr(comun, "DATOS", tmp_path)
    (tmp_path / "articulos").mkdir()
    ruta = tmp_path / "articulos" / "2026-12-16.jsonl"
    ruta.write_text(json.dumps(_fila(), ensure_ascii=False) + "\n", encoding="utf-8")
    monkeypatch.setenv("AFLUENTES_CLAVE", "frase")
    assert comun.cifrar_guardados() == 1
    assert "Texto de prueba" not in ruta.read_text(encoding="utf-8")
    assert comun.cifrar_guardados() == 0


def test_reescribir_sin_clave_conserva_cifrado(tmp_path, monkeypatch):
    monkeypatch.setenv("AFLUENTES_CLAVE", "frase")
    ruta = tmp_path / "a.jsonl"
    comun.anexar_jsonl(ruta, [_fila()])
    monkeypatch.delenv("AFLUENTES_CLAVE")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    comun.reescribir_jsonl(ruta, comun.leer_jsonl(ruta))
    monkeypatch.setenv("AFLUENTES_CLAVE", "frase")
    assert comun.leer_jsonl(ruta)[0]["titulo"] == "Texto de prueba"
