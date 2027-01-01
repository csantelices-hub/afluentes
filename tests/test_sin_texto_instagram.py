"""El texto de Instagram no puede quedar a la vista: ni en el tablero, ni en data/, ni en el registro de la corrida (que
en GitHub es público). Corre el flujo completo con datos inventados y una IA de mentira, y busca una marca que solo
llevan los textos de Instagram."""
import json
import os
import random
import re
import subprocess
import sys
from pathlib import Path

from afluentes import comun

RAIZ = Path(__file__).resolve().parent.parent
MARCA = re.compile(r"qzmarca\d+", re.I)  # distinta en cada texto: las palabras sueltas de un grupo sí se publican

CORRIDA = '''
import itertools, json, re, sys, types
n = itertools.count(1)
class Mensajes:
    def create(self, **k):
        p = str(k.get("messages"))
        if "coherente" in p:
            r = {"coherente": True, "fuera": [], "ruido": "no", "nombre": f"Hecho inventado numero {next(n)}", "busqueda": "agua",
                 "marco": "conflicto", "resumen": "Resumen inventado.", "motivo": ""}
        else:
            r = {}
        return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text=json.dumps(r))], stop_reason="end_turn",
                                     usage=types.SimpleNamespace(input_tokens=1, output_tokens=1,
                                     cache_read_input_tokens=0, cache_creation_input_tokens=0))
if CON_IA:
    import anthropic
    anthropic.Anthropic = lambda *a, **k: types.SimpleNamespace(messages=Mensajes())
from afluentes import main
main.correr(con_red=False, publicar_igual=True)
'''


def _preparar(tmp_path, monkeypatch):
    env = os.environ | {"AFLUENTES_DATOS": str(tmp_path / "d"), "AFLUENTES_SITIO": str(tmp_path / "s"),
                        "AFLUENTES_CLAVE": "frase de prueba", "PYTHONPATH": str(RAIZ)}
    env.pop("ANTHROPIC_API_KEY", None)
    subprocess.run([sys.executable, str(RAIZ / "herramientas" / "datos_de_ejemplo.py")], env=env, check=True, capture_output=True)
    monkeypatch.setenv("AFLUENTES_CLAVE", "frase de prueba")
    rng, k = random.Random(3), 0
    for ruta in sorted((tmp_path / "d" / "articulos").glob("*.jsonl")):
        filas = comun.leer_jsonl(ruta)
        for a in filas:
            if rng.random() < 0.7:
                k += 1
                a |= {"canal": "instagram", "titulo": f"{a['titulo']} qzmarca{k}", "enlace": f"https://www.instagram.com/p/x{k}",
                      "interacciones": 50}
        comun.reescribir_jsonl(ruta, filas)
    assert k > 100
    return env


def _correr(env, con_ia):
    if con_ia:
        env = env | {"ANTHROPIC_API_KEY": "x"}
    r = subprocess.run([sys.executable, "-c", CORRIDA.replace("CON_IA", str(con_ia))], env=env, capture_output=True, text=True, cwd=RAIZ)
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout + r.stderr


def test_el_texto_de_instagram_no_queda_a_la_vista(tmp_path, monkeypatch):
    env = _preparar(tmp_path, monkeypatch)
    for con_ia in (False, True):
        registro = _correr(env, con_ia)
        sucios = [str(f.relative_to(tmp_path)) for f in tmp_path.rglob("*") if f.is_file() and MARCA.search(f.read_text(encoding="utf-8"))]
        assert sucios == [], f"con IA: {con_ia}"
        assert not MARCA.search(registro), [x[:80] for x in registro.splitlines() if MARCA.search(x)][:3]
        d = json.loads((tmp_path / "s" / "data" / "latest.json").read_text(encoding="utf-8"))
        assert d["narrativas"] and any(n["titulares"] for n in d["narrativas"])  # los de medios sí se muestran
        assert any(n["interacciones"] for n in d["narrativas"])  # y las publicaciones de Instagram se siguen contando
    revisadas = json.loads((tmp_path / "d" / "estado" / "narrativas_ia.json").read_text(encoding="utf-8"))["detalle"]
    assert any(x["ejemplos"] for x in revisadas)


def test_ejemplos_de_un_grupo_solo_de_instagram_nombran_las_cuentas():
    ig = [{"fuente": f, "titulo": "Texto de Instagram", "canal": "instagram"} for f in ("B", "A", "B")]
    assert comun.titulares_a_la_vista(ig) == ["(solo Instagram: A, B)"]
    assert comun.titulares_a_la_vista(ig + [{"fuente": "C", "titulo": "Nota", "canal": "google"}]) == ["Nota"]
    assert comun.titulares_a_la_vista([]) == []
    assert comun.representativo({"central": "Texto de Instagram", "articulos": ig + [{"fuente": "C", "titulo": "Nota"}]}) == "Nota"
