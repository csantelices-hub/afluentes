# Afluentes: instrucciones para Claude

## Dónde están los datos

- `main` tiene el código, la configuración (`config/`) y el tablero (`site/`, con `site/data/latest.json` y el historial
  que muestra la página).
- Los datos crudos (publicaciones, cachés de IA, estado de las fuentes, tendencias) están en la rama **`datos`**, cuya
  raíz es lo que el código espera en `data/`. Para trabajar con ellos:
  `git clone --depth 1 -b datos https://github.com/csantelices-hub/afluentes.git data` (desde la raíz del repo;
  `data/` está en `.gitignore`). Para leer un archivo suelto: `git fetch origin datos` y
  `git show origin/datos:estado/salud_fuentes.json`.
- Las acciones bajan esa rama dentro de `data/` y la guardan con `herramientas/guardar_datos.sh`. Los lunes la corrida
  diaria compacta su historia a un solo commit, después de subir un respaldo como release `respaldo-datos-AAAA-MM-DD`
  (quedan los últimos 4). Antes los datos estaban en `main` y el repositorio crecía unos 7 MB al día.
- El texto de Instagram no puede quedar a la vista (ni en el tablero, ni en `data/`, ni en el registro de las acciones):
  para dejar titulares de ejemplo en un archivo usa `titulares_a_la_vista` o `representativo` de `afluentes/comun.py`.
  `tests/test_sin_texto_instagram.py` lo revisa de punta a punta. El 31-dic-2026 se limpió lo ya publicado; la historia de
  `main` y los respaldos anteriores a esa fecha todavía lo tienen.
- No escribas en la rama `datos` a mano salvo para reparar algo: la escriben las acciones.

## Corridas

- La corrida «Diario» la lanza la tarea programada «Lanzar Diario de Afluentes» a las 6:33 de Chile; la hora de GitHub
  (11:17 UTC: 8:17 en verano, 7:17 en invierno) queda de respaldo. Ninguna corrida se repite si ya hay datos del día:
  para repetirla a mano, lánzala con `-f "inputs[forzar]=true"`. Las demás tandas de Instagram son la acción «Instagram»,
  seis al día (en verano 8:47, 11:47, 14:47, 17:43, 20:43 y 23:43 de Chile; una hora antes en invierno; si se atrasan
  no importa).
  GitHub usa hora universal: las horas en Chile cambian una hora con el horario de invierno.
- Si la IA acepta un grupo pero no lo nombra (1-ene-2027: se perdió el desempleo, con 30 medios), se le pide solo el nombre y
  que diga qué titulares tratan de eso (`marcos._solo_nombre` y `_segunda_mirada`); si no es la mayoría, queda fuera. En
  `narrativas_ia.json` el motivo lo dice: «el nombre se pidió aparte».
- «Diagnóstico IA» muestra por qué la IA deja o descarta cada narrativa candidata, sin publicar nada.
- Uniones de narrativas (Cata, 28-dic-2026): se unen el mismo hecho, sus efectos directos y lo que lo rodea; las decisiones de
  autoridades sobre un caso (clausura, imputación, renuncias) son narrativas aparte, agrupadas bajo el caso («caso» en
  cada narrativa). Solo se unen solas las casi idénticas (`union_contenido.unir` 0,5; con 0,35 se unió sola la
  imputación del CEO de Anglo con el Mapocho); lo demás lo decide la IA con los pares `no_unir` / `unir` de
  `config/correcciones_ia.yaml` (`no_unir` se respeta siempre; `unir` se fuerza solo si el nombre calza casi igual).
  Una narrativa incluye lo que rodea al hecho (reacciones, seguimientos, análisis, prevención) y las leyes económicas
  similares de la misma semana van juntas (Cata, 28-dic-2026). Cupos: 12 de medio ambiente y energía y 8 del resto
  (`max_narrativas_bloque`); la selección vive en `afluentes/seleccion.py`, que usan la corrida y el diagnóstico.
- Vigía (`afluentes/vigia.py`, 31-dic-2026): busca, sin agrupar, lo que de pronto nombran muchos medios y no quedó en
  ninguna narrativa. Lo que encuentra entra como candidata y pasa por la misma revisión de la IA; lo que queda fuera se
  anota con su motivo en `estado/vigia.json` (últimos 14 días). Lo que se habló poco se omite a propósito (Cata). Ajustes en
  `vigia` de `config/ajustes.yaml`; `rescate_max: 0` lo apaga.
- Medios grandes: Google Noticias corta en ~100 resultados. Los que llenan la consulta quedan en
  `estado/medios_grandes.json` y se leen además en cada tanda de la acción «Instagram» (`recolectar_medios --grandes`),
  desde la última lectura. Los que ni así caben quedan en `google.en_tope` de `estado/fuentes.json`. La prueba de los lunes
  anota en `sin_medir` los medios que no puede medir y por qué. Rige desde la corrida del 1-ene-2027: entran cerca de 17 %
  más publicaciones por día (sin Instagram), así que los totales de antes y después de esa fecha no se comparan.
- Eco y origen (Cata, 31-dic-2026; en el tablero desde la corrida del 2-ene-2027): `afluentes/eco.py` compara las reacciones
  de Instagram con lo normal de cada cuenta y dice «más» o «menos» solo si es muy difícil que sea casualidad; el tablero ya
  no muestra un «nicho de entrada» ni afirma dónde apareció primero un tema (`metricas.aparicion`). Ajustes en `eco`.
- Criterios de la IA: `config/correcciones_ia.yaml` (criterios y casos que Cata decidió). La IA los lee en cada
  corrida; la revisión de los lunes le muestra a Cata las decisiones dudosas de la semana y anota ahí sus respuestas.
  El tablero muestra todo, ordenado: medio ambiente y energía y minería arriba (`temas_arriba` en ajustes), luego
  «Otros temas»; dentro de cada bloque, por publicaciones. Deporte, farándula y efemérides quedan fuera salvo que
  crucen a debate público.

## Fuentes: el repositorio y la planilla van siempre juntos

Las fuentes están en dos lugares que deben coincidir siempre:

- `config/nichos.yaml` (lo que usa la corrida diaria);
- la planilla **Fuentes de Afluentes** (Claude Sheets, https://claude.ai/artifact/JEUBe3zuNQ7LTZRmXmwQLf,
  id `8b8cc753-2682-4164-bcda-b8736f133da0`, hoja «Fuentes»), que es donde el equipo las mira y las edita.

**No hay sincronización diaria** (la tarea programada «Sincronizar fuentes de Afluentes» está apagada a
propósito desde el 22-dic-2026, por decisión de Cata). En su lugar:

**Cada vez que cambies fuentes en `config/nichos.yaml` (agregar, quitar, cambiar una cuenta, un sitio, un
nicho, una postura…), actualiza la planilla en la misma sesión, antes de dar el trabajo por terminado.**

Procedimiento:

1. Lee la hoja «Fuentes» completa con el conector Claude Docs (`guide` con `topic.sheets`, luego `read` del
   proyecto para el nodo del workbook, luego `readCells` en partes de unas 300 filas). Guarda las filas
   (encabezado incluido) como lista JSON en un archivo temporal fuera del repo.
2. Compara: `python herramientas/planilla_a_nichos.py filas.json --revisar`. Lo que el informe llama
   «agregadas» está en la planilla y no en el repo; «quitadas», en el repo y no en la planilla; «cambiadas»,
   distinto en los dos. Revisa cada diferencia contra `config/nichos.yaml`.
3. Escribe en la planilla solo las diferencias, en un único `applyEdits`. `python herramientas/nichos_a_planilla.py
   filas.json <revisión> [extras.json]` lo arma (celdas que cambian, filas nuevas al final de la hoja, filas quitadas
   de abajo hacia arriba y la pestaña de cambios); `extras.json` trae estado, última publicación, notas y de dónde
   sale el dato para cada fuente nueva o cambiada. Revisa el resultado antes de enviarlo:
   - fuentes cambiadas: las celdas que cambian, y en «Verificado en» de dónde sale el dato (por ejemplo,
     «API de Instagram 22 dic: @cuenta, última publicación …»);
   - fuentes nuevas: una fila al final de la hoja, con «Estado» y «Notas»;
   - fuentes quitadas: borra la fila (no la dejes con otro estado: el script la volvería a copiar);
   - lee antes la columna «Notas» de cada fila que toques: si dice algo que choca con el cambio (por
     ejemplo «cuenta personal, no la del Gobierno»), pregúntale a Cata antes de escribir;
   - anota todo en una pestaña «Cambios <día> <mes>» (columnas Fuente, Cambio, Motivo), como las anteriores.
4. Verifica: vuelve a leer la hoja y corre otra vez `--revisar`. Debe dar 0 agregadas, 0 quitadas y
   0 cambiadas. Los avisos de filas sin dónde leerlas son conocidos y no impiden nada.

Si Cata cambia fuentes en la planilla y pide pasarlas al repo, es el mismo script sin `--revisar`
(escribe `config/nichos.yaml`); revisa su informe antes de hacer commit.

Para verificar cuentas antes de agregarlas o cambiarlas, usa la acción «Buscar fuentes» sobre la rama
`busqueda` (archivo de entrada en `herramientas/busqueda/`, ver `afluentes/buscar_fuentes.py`): consulta la API
de Instagram, el feed de YouTube y Google Noticias de verdad.
