#!/usr/bin/env bash
# Antes de la corrida diaria: si las pruebas («Pruebas») del último cambio de código fallaron, vuelve el código
# (afluentes/, config/, herramientas/, requirements.txt) a la versión del último cambio que las pasó. Los datos y el
# tablero no se tocan. Escribe en $GITHUB_OUTPUT `aviso=` (vacío si no hizo falta) para que el tablero lo muestre.
# Necesita GH_TOKEN y un checkout con historia (fetch-depth).
set -uo pipefail
rutas="afluentes config herramientas requirements.txt tests"
salida="${GITHUB_OUTPUT:-/dev/null}"
codigo=$(git log -1 --format=%H -- $rutas)
[ -z "$codigo" ] && { echo "aviso=" >> "$salida"; exit 0; }

# La corrida de Pruebas más reciente que incluye ese cambio (su commit es ese o uno posterior).
estado_de() {
  gh api "repos/$GITHUB_REPOSITORY/actions/workflows/pruebas.yml/runs?branch=main&per_page=30" \
    --jq '.workflow_runs[] | [.head_sha, .status, (.conclusion // "")] | @tsv' 2>/dev/null |
  while IFS=$'\t' read -r sha st con; do
    if git merge-base --is-ancestor "$codigo" "$sha" 2>/dev/null; then echo "$st $con"; break; fi
  done
}
estado=$(estado_de)
for i in $(seq 1 20); do   # si las pruebas siguen corriendo, se espera hasta 10 minutos
  case "$estado" in "completed "*|"") break ;; esac
  sleep 30; estado=$(estado_de)
done
echo "Pruebas del último cambio de código (${codigo:0:7}): ${estado:-sin corrida}"
if [ -z "$estado" ] || [ "$estado" = "completed success" ]; then echo "aviso=" >> "$salida"; exit 0; fi

bueno=$(gh api "repos/$GITHUB_REPOSITORY/actions/workflows/pruebas.yml/runs?branch=main&status=success&per_page=1" \
  --jq '.workflow_runs[0].head_sha' 2>/dev/null)
if [ -z "$bueno" ] || ! git cat-file -e "$bueno^{commit}" 2>/dev/null; then
  echo "::warning::Las pruebas del último cambio fallaron y no se encontró una versión anterior que las pasara: se corre igual."
  echo "aviso=Las pruebas del último cambio de código fallaron y no hay una versión anterior probada: los resultados pueden tener errores." >> "$salida"
  exit 0
fi
# ¿La configuración de esa versión es distinta de la actual? Entonces también vuelven las fuentes o los criterios.
config_distinta=""
git diff --quiet --diff-filter=MD "$bueno" HEAD -- config || config_distinta=$(git diff --name-only --diff-filter=MD "$bueno" HEAD -- config | sed 's#config/##' | paste -sd, - | sed 's/,/, /g')
git checkout "$bueno" -- afluentes config herramientas requirements.txt
echo "::warning::Las pruebas del cambio ${codigo:0:7} fallaron: se corre con el código de ${bueno:0:7}."
extra=""
[ -n "$config_distinta" ] && extra=" También se usó la configuración de esa versión (${config_distinta}): si ese día se cambiaron fuentes o criterios de la IA, esta corrida no los tiene."
echo "aviso=Las pruebas del último cambio de código fallaron: esta corrida usó la última versión que las pasó (${bueno:0:7}). Hay que revisar el cambio ${codigo:0:7}.${extra}" >> "$salida"
