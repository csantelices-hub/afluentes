# Afluentes: instrucciones para Claude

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
3. Escribe en la planilla solo las diferencias, en un único `applyEdits`:
   - fuentes cambiadas: las celdas que cambian, y en «Verificado en» de dónde sale el dato (por ejemplo,
     «API de Instagram 22 dic: @cuenta, última publicación …»);
   - fuentes nuevas: una fila al final de su nicho, con «Estado» y «Notas»;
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
