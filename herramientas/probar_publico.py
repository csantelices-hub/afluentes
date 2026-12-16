"""Prueba (no escribe nada): ¿distingue bien la IA si un titular es asunto público?

Toma una muestra fija de titulares de la última semana, 20 por tema de agenda, y le pide a Claude
que marque cada uno como asunto público (1) o no (0). Imprime tema | marca | titular para revisarlo
a mano. Se corre con el workflow «Probar asunto público».
"""
import json
import random
import sys
from collections import defaultdict

sys.path.insert(0, ".")
from afluentes import agenda  # noqa: E402
from afluentes.comun import articulos_recientes, hoy, preguntar_claude  # noqa: E402

DEFINICION = agenda.DEFINICION_PUBLICO if hasattr(agenda, "DEFINICION_PUBLICO") else ""


def main():
    arts = articulos_recientes(7, hoy())
    agenda.clasificar(arts, con_ia=False)
    por_tema = defaultdict(list)
    for a in arts:
        por_tema[a["tema"]].append(a)
    random.seed(7)
    muestra = []
    for t in sorted(por_tema):
        muestra += random.sample(por_tema[t], min(20, len(por_tema[t])))
    for i in range(0, len(muestra), 80):
        lote = muestra[i:i + 80]
        lista = "\n".join(f"{k}. {a['titulo'][:160]}" for k, a in enumerate(lote))
        prompt = (DEFINICION + "\n\n" + lista + "\n\nResponde solo con un objeto JSON {\"número\": 1 o 0} para todos.")
        texto = preguntar_claude("prueba_publico", prompt, 12 * len(lote) + 100)
        res = json.loads(texto[texto.find("{"): texto.rfind("}") + 1])
        for k, a in enumerate(lote):
            print(f"{a['tema']}|{res.get(str(k))}|{a['titulo'][:110]}")


if __name__ == "__main__":
    main()
