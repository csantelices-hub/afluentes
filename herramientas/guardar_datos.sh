#!/usr/bin/env bash
# Guarda la carpeta data/ (un clon de la rama `datos`) en GitHub.
#
# Uso, desde la raíz del repositorio, en una acción con permiso contents: write y GH_TOKEN:
#     bash herramientas/guardar_datos.sh "Mensaje del commit" [compactar]
#
# Los datos crudos viven en la rama `datos`, no en `main`: guardarlos en main hacía crecer el repositorio unos
# 7 MB al día. Con `compactar`, los lunes la rama se reemplaza por un solo commit con los datos actuales (así su
# historia no crece), después de subir un respaldo comprimido como release «respaldo-datos-AAAA-MM-DD». Se guardan
# los últimos 4 respaldos.
# Variables para el ensayo (acción «Ensayo de respaldo»): RAMA_DATOS (por defecto datos), PREFIJO_RESPALDO (por
# defecto respaldo-datos) y FORZAR_COMPACTAR=1 (compacta aunque no sea lunes).
set -euo pipefail

mensaje="${1:?falta el mensaje}"
modo="${2:-}"
rama="${RAMA_DATOS:-datos}"
prefijo="${PREFIJO_RESPALDO:-respaldo-datos}"
lunes="$(date -u +%u)"; [ "${FORZAR_COMPACTAR:-}" = "1" ] && lunes=1
cd data
git config user.name "afluentes-bot"
git config user.email "afluentes-bot@users.noreply.github.com"
git add -A
git diff --cached --quiet && { echo "Datos: sin cambios"; exit 0; }
git commit -q -m "$mensaje"

if [ "$modo" = "compactar" ] && [ "$lunes" = "1" ] && ! git ls-remote --exit-code --tags origin "${prefijo}-$(date -u +%F)" >/dev/null 2>&1; then
  hoy="$(date -u +%F)"
  archivo="/tmp/datos-${hoy}.tar.gz"
  tar --exclude=.git -czf "$archivo" .
  gh release create "${prefijo}-${hoy}" "$archivo" --repo "$GITHUB_REPOSITORY" --target main \
    --title "Respaldo de datos ${hoy}" \
    --notes "Copia de la rama datos antes de compactar su historia. Para restaurar: descargar y descomprimir en data/."
  # Se borran los respaldos más antiguos (quedan 4).
  gh release list --repo "$GITHUB_REPOSITORY" --limit 100 --json tagName --jq '.[].tagName' \
    | grep "^${prefijo}-" | sort -r | tail -n +5 \
    | while read -r tag; do gh release delete "$tag" --repo "$GITHUB_REPOSITORY" --cleanup-tag -y; done || true
  git checkout -q --orphan compactada
  git commit -q -m "Datos al ${hoy} (historia compactada; respaldo en el release ${prefijo}-${hoy})"
  git push -q -f origin "compactada:${rama}"
  echo "Datos: rama compactada y respaldo subido"
  exit 0
fi

for i in 1 2 3; do
  if git push -q origin "HEAD:${rama}"; then echo "Datos guardados"; exit 0; fi
  # Otra acción guardó antes: se trae lo nuevo y se reaplica encima (lo de esta corrida gana en conflictos).
  git fetch -q --depth=50 origin "$rama"
  git rebase -q -X theirs FETCH_HEAD || { git rebase --abort || true; }
  sleep 10
done
exit 1
