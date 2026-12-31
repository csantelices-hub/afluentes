# Libro de códigos de Afluentes

**Versión 1.5 · 29 de diciembre de 2026.** Reúne en un solo lugar cómo Afluentes decide qué es cada cosa. Sirve
para tres usos: que las personas que codifican a mano apliquen las mismas reglas que la IA, que el equipo revise
decisiones dudosas con un criterio común y que terceros entiendan el método.

Las reglas que la IA aplica en cada corrida viven en el código y la configuración; este documento las explica. Si
algo de aquí cambia, hay que cambiar también el archivo indicado entre corchetes, y subir la versión (sección 10).

---

## 1. Unidades

| Unidad | Qué es | Ejemplo |
|---|---|---|
| **Publicación** | Un titular de medio (Google Noticias, RSS, sitio propio), un video de YouTube o un post de Instagram de una fuente de la canasta. | «Sernageomin ordena la clausura de Los Bronces» (TVN) |
| **Narrativa** | Un hecho o debate concreto del que hablan al menos 3 fuentes distintas en la semana. | «Renuncia de Cristián Muga en ENAP» |
| **Caso** | Varios hechos distintos que vienen del mismo origen. Agrupa narrativas, no las une. | «Crisis del Mapocho»: el derrame, la querella, la imputación del CEO, la renuncia de Muga, el pedido de renuncia de la ministra Toledo |
| **Nicho** | Comunidad de fuentes (16): ambientalismo, derecha digital, farándula, regiones, etc. Cada fuente tiene un nicho principal. | |

Ventana: los últimos 7 días, contados hacia atrás desde el día de la corrida.

## 2. Fuentes, nichos y postura [config/nichos.yaml y planilla «Fuentes de Afluentes»]

- Una fuente entra si **publica seguido y opina o informa para su comunidad**. Quedan fuera los organismos del
  Estado, las universidades e institutos que no opinan, las empresas que solo hacen publicidad y las fundaciones de
  servicio (decisiones del 10-dic).
- **Nicho principal**: la comunidad a la que le habla. Un medio generalista va en «Medios generales» aunque publique
  farándula; un canal o radio regional va en «Regiones» (decisiones del 16-dic).
- **Postura** (derecha / izquierda): solo para fuentes cuya línea política es explícita (partidos, centros de
  estudio, medios y cuentas de opinión política). Se usa para la inclinación y para las etiquetas de los titulares
  en el prompt de narrativas.
- «Medios generales» no cuenta para decir que una narrativa **cruzó** a otra comunidad (sí cuenta para todo lo demás).

## 3. Filtro de ruido: lo que no es noticia [afluentes/comun.py: es_ruido]

Se descarta antes de guardar, y queda contado por motivo en `estado/fuentes.json`.

| Motivo | Se descarta | No se descarta (contraejemplo) |
|---|---|---|
| programa | Episodios y noticieros del día («Meganoticias Prime - Lunes 28 de diciembre»); guías de transmisión («¿Dónde ver Colo Colo vs U? Horario y canal»); tramos de radio; horóscopo; resultados de Kino o Loto; «EN VIVO» de deporte o programas | Una noticia que además trae la fecha («Aguas Andinas informa cortes de agua… HOY sábado 5 de diciembre»); «EN VIVO \| Incendio forestal en Viña»; «Cómo ver el eclipse solar» |
| publicidad | Códigos promocionales, casas de apuestas, casinos online | «Senado aprueba ley que regula las casas de apuestas» |
| no es noticia / vacío / corto / producto / aviso legal | Portadas de sección, páginas de archivo, fichas de producto, titulares de menos de 4 palabras | |

Regla de la fecha: un titular con fecha al final es programa solo si, sacando la fecha, quedan 5 palabras o menos,
o si dice que es un programa, noticiero, edición, episodio, matinal, podcast o transmisión en vivo.

## 4. Tema de agenda de cada publicación [config/agenda.yaml y criterios_tema en config/correcciones_ia.yaml]

**Regla general: el tema es el asunto principal del titular**, no quién habla ni dónde ocurre. Un titular que es
parte de un caso más grande igual va en su propio tema; el caso los agrupa después (Cata, 28-dic).

| Tema | Incluye | Va en otro tema |
|---|---|---|
| medio_ambiente | Contaminación, agua como recurso, sequía, incendios forestales, residuos, áreas protegidas, fauna silvestre, pesca y mar, evaluación ambiental, clima y alertas de calor o lluvias | Faena minera (energía); verduras contaminadas como riesgo para la salud (salud) |
| energia_mineria | Proyectos mineros y energéticos, litio, cobre, tarifas eléctricas, empresas del sector; **la operación de una faena** (clausura, permisos, paralización, gremio minero), aunque sea por un daño ambiental | Cortes de luz en un barrio (vivienda_ciudad); el daño ambiental mismo (medio_ambiente) |
| economia (**Economía, trabajo y pensiones**) | Precios, inflación, impuestos, presupuesto, Banco Central, empresas y mercados; **bonos, IFE, subsidios (también el Subsidio Eléctrico) y ayudas del Estado en plata**; empleo y desempleo, sueldos y reajustes, sindicatos y huelgas, pensiones y AFP. Desde el 29-dic incluye el antiguo tema trabajo_pensiones | Ofertas y horarios del comercio (estilo_vida) |
| seguridad | Delitos, crimen organizado, operativos, cárceles, estafas, ciberdelitos; protestas con detenidos | Corrupción (probidad); accidentes de tránsito (vivienda_ciudad) |
| probidad_justicia | Corrupción, fraudes con recursos públicos, Fiscalía, Contraloría, tribunales, imputaciones, comisiones investigadoras; renuncias por conflicto de interés (Muga en ENAP) | |
| gobierno_politica | Gobierno, Congreso, partidos, elecciones, encuestas, nombramientos, disputas políticas (la Cámara pide la renuncia de una ministra) | |
| salud | Sistema de salud, hospitales, enfermedades, Isapres y Fonasa; alertas sanitarias (Minsal restringe venta de lechugas) | |
| vivienda_ciudad | Vivienda, campamentos, urbanismo, transporte, obras viales, accidentes de tránsito, cortes de luz o agua en la ciudad, situación de calle | |
| educacion, migracion, genero_derechos, pueblos_indigenas, internacional, tecnologia, animales, religion | Ver definiciones en config/agenda.yaml | |
| deporte_espectaculos | Deporte, música, cine, televisión, farándula, cultura y espectáculos | Videojuegos (tecnología); panoramas y vida cotidiana (estilo_vida) |
| **estilo_vida** (nuevo, 28-dic) | Panoramas y paseos, gastronomía y recetas, moda y belleza, bienestar y autocuidado, compras, ofertas y horarios del comercio, viajes, curiosidades y tendencias | Precios e inflación (economía); sistema de salud (salud); farándula (deporte_espectaculos) |
| otros | Saludos, avisos, publicidad o lo que no calza en ningún tema | |

**Tema secundario** (Cata, 29-dic): una narrativa tiene un tema principal (el de la mayoría de sus titulares, o el que
fijó el equipo) y puede tener uno secundario: el que fijó el equipo (`tema:economia+energia_mineria`) o el que tiene al
menos el 25 % de sus publicaciones. El secundario se muestra en el detalle («también …»); el bloque y el orden del
tablero los decide el principal. Cada titular sigue teniendo un solo tema.

**Trabajo y pensiones se unió a economía** (Cata, 29-dic): bonos, reajustes y sueldos se confundían entre los dos. Lo
ya clasificado como trabajo_pensiones se lee como economía sin volver a clasificar; la serie por tema junta los dos
hacia atrás.

El tema estilo_vida se creó porque era la principal diferencia entre la persona que codificó y la IA (17 de 57
desacuerdos: la persona ponía estas cosas en «otros» y la IA en «deporte y espectáculos»). Con su creación, los
titulares ya clasificados de deporte y espectáculos, otros y economía se vuelven a clasificar de a poco (versión 6 del
prompt de temas); mientras eso termina, esos tres temas y estilo_vida no son comparables entre semanas.

**Asunto público** (sí / no) [afluentes/agenda.py: DEFINICION_PUBLICO]: hechos o debates sobre decisiones, políticas,
leyes, autoridades, instituciones o servicios públicos; delitos, justicia y seguridad; economía del país cuando afecta
a la gente; conflictos sociales o ambientales; derechos de grupos; prevención de desastres. No: deporte, espectáculos,
estilo de vida, consejos de salud, recetas, consumo, pronóstico del tiempo sin emergencia, curiosidades, efemérides,
religión devocional, programación de radio o TV.

## 5. Narrativas: qué queda y qué no [afluentes/marcos.py y criterios en config/correcciones_ia.yaml]

Una narrativa es un hecho con todo lo que lo rodea: las reacciones y declaraciones de políticos, gremios y
autoridades; los seguimientos y actualizaciones; los análisis del mismo ámbito (en una encuesta de aprobación, las
notas sobre la caída y sus causas); y las notas de prevención o de salud que el hecho provoca (con el calor, cómo
protegerse), aunque vengan de otro tema. Esos titulares no son ajenos a la narrativa (Cata, revisión de 10 narrativas
del 28-dic).

Las narrativas candidatas salen de agrupar titulares parecidos dentro de cada tema (sin IA). Luego la IA revisa cada
grupo y decide:

**Queda** si la mayoría de la muestra trata de una misma noticia o debate concreto: 60 % o más (50 % en medio
ambiente), y al menos 3 fuentes después de sacar lo ajeno.

**Queda fuera** si es:

| Motivo | Regla | Ejemplos decididos |
|---|---|---|
| Mezcla | Menos del 60 % (50 % en medio ambiente) trata de lo mismo | «Titulares sobre temas distintos» |
| Deporte o farándula sin debate público | Salvo que cruce a debate público. Los famosos y humoristas que comentan un caso de debate público sí cuentan: son parte del caso | Fuera: muerte de Clint Eastwood, matrimonio de Boric. Queda: detención de Angélica Sepúlveda (cruza a seguridad y migración) |
| Efeméride | Fiesta, aniversario o día internacional sin anuncio, polémica ni decisión. **Queda si la cubren 20 fuentes o más** | Queda: Viejito Pascuero en Valparaíso (25 fuentes); Virgen del Carmen (trae misas y una ruta nueva) |
| Saludo | Saludos y mensajes de fiestas: fuera siempre, aunque sean muchos | Saludos navideños (51 fuentes) |
| Nota de servicio | Cómo postular, cuándo se paga, horarios, cierres, qué comprar: no es narrativa sola. Va con la narrativa de su hecho; sin anuncio, votación o polémica, fuera | Subsidio Eléctrico 2027: fuera |

**Cupos** [config/ajustes.yaml: max_narrativas_bloque]: hasta 12 narrativas de medio ambiente y energía y minería, y
hasta 8 de los demás temas. Los dos bloques no compiten por tamaño: una narrativa ambiental de 3 fuentes puede entrar
aunque haya noticias de otros temas más grandes. Dentro de cada bloque entran las de más fuentes, con un máximo por
tema (medio ambiente 12, energía 8, otros 2, deporte y espectáculos 1…).

**Complemento** [afluentes/seleccion.py: completar]: después de elegir las narrativas, se le ofrecen a la IA hasta 20
grupos chicos que se parecen a alguna (por ejemplo, los agricultores afectados por un derrame o las recomendaciones
por el calor). La IA dice la relación con la tabla de la sección 6 y solo se suman los que van juntos; los demás no
se muestran.

**Tema de una narrativa**: el de la mayoría de sus titulares, salvo que el equipo haya fijado otro (`ejemplos` con
tema:, cuando el nombre calza casi igual). La renuncia de Muga va en probidad y justicia porque renunció por conflicto
de interés, aunque sus titulares hablen de ENAP.

Los casos que decidió el equipo (`ejemplos` con queda / fuera) mandan sobre el juicio de la IA cuando el nombre calza
casi igual. Si la IA se contradice (nombra una noticia concreta pero dice mezcla y marca todo o nada como ajeno), se le
pregunta de nuevo, en positivo, qué titulares tratan de esa noticia.

## 6. Uniones: cuándo dos narrativas son una [afluentes/marcos.py: unir_repetidas]

| Relación entre A y B | ¿Se unen? | Ejemplo |
|---|---|---|
| Mismo hecho (contado distinto, o en general y por un detalle) | Sí | «Contaminación del río Mapocho» y «Derrame minero de Los Bronces»; el tranque de relaves de Los Bronces y el derrame |
| Seguimiento (actualizaciones, nuevos datos de los días siguientes) | Sí | El ataque de Estados Unidos a Cuba y las noticias que lo actualizan |
| Efecto directo (sobre personas, economía o territorio) | Sí | El derrame y la muerte de aves y peces, la crisis hídrica, los agricultores afectados |
| Reacción o declaración (opinan, critican, piden o proponen algo, sin decidir) | Sí | La reforma MK4 y las declaraciones de parlamentarios; las propuestas de Boric a Kast y el debate sobre el estado de catástrofe, con la crisis del Mapocho |
| Análisis del mismo ámbito | Sí | La encuesta de aprobación y las notas sobre la caída y sus causas |
| Prevención o salud que provoca el hecho | Sí, aunque venga de otro tema | El aviso de altas temperaturas y cómo reconocer un golpe de calor |
| Relato general del caso que cuenta el hecho principal, aunque mencione decisiones de pasada | Sí | «Crisis ambiental del río Mapocho» con «Contaminación del río Mapocho y agua potable» |
| Leyes o reformas económicas similares de la misma semana | Sí, con un nombre que diga qué cambia en cada una | Reajuste del sector público, reforma MK4 y bono por hijo (Cata cambió el «separar» anterior) |
| Nota de servicio de un hecho | Sí, con ese hecho | «Cuándo se paga el bono» con el bono |
| **Decisión de autoridad** (clausura, imputación, querella, renuncia, pedido de renuncia, medida cautelar) | **No**: es su propia narrativa, aunque hable del mismo caso. Manda sobre el relato solo si una de las dos trata principalmente de esa decisión | Querella, imputación del CEO y renuncia de Muga: separadas entre sí y del derrame |
| Medidas de distintas autoridades que detienen la misma faena | Sí (excepción a la fila anterior) | Paralización de la SMA y el Tribunal Ambiental con la clausura de Sernageomin en Los Bronces |
| Calor e incendios forestales | Solo si hay mucha conversación de los dos (20 fuentes o más cada uno) y los titulares los relacionan; un incendio suelto no se suma al calor | Aviso de altas temperaturas e incendio de pastizales en Rancagua: separados |
| Hechos distintos (dos nombramientos, dos decisiones del mismo ministro, leyes de ámbitos distintos) | No | Debate sobre la Ley de 40 Horas y renuncia de Rau |

Se unen solas, sin IA, solo las de titulares casi idénticos (similitud ≥ 0,5). Lo demás lo decide la IA clasificando la
relación, y el código une según esta tabla. Los pares `no_unir` del equipo no se unen nunca; los `unir`, si el nombre
calza casi igual. Todo queda anotado en `estado/narrativas_ia.json` con quién decidió y por qué.

**Título fijo** [afluentes/continuidad.py]: cada narrativa conserva un título genérico mientras siga apareciendo; se
reconoce de un día a otro por las publicaciones que comparte (30 % o más). Debajo va «Hoy: …», con lo concreto del día
(ahí se aplica la regla de que el nombre dice qué cambia). Si pasa más de 3 días sin aparecer, se cierra; si vuelve, es
nueva, con una nota de que ya había aparecido.

## 7. Casos [afluentes/marcos.py: asignar_casos]

Un caso agrupa narrativas que vienen del mismo origen, incluidas las de otros temas (las verduras contaminadas, las
protestas, el impacto económico, los famosos que lo comentan). No basta compartir área, gobierno o protagonista. Una
encuesta de aprobación va en un caso solo si sus titulares atribuyen el cambio principalmente a ese caso; si ponen
otros factores como principales (desempleo, cambio de gabinete), no va [config/correcciones_ia.yaml: criterios_caso].
Por ahora la caída de la aprobación de Kast va en el caso Mapocho (Cata, 28-dic), y la revisión de los lunes vigila
qué factores citan las encuestas. También van en el caso Mapocho el debate sobre las responsabilidades de Anglo
American y los estándares de la minería (como narrativa propia) y el riesgo de deshielos en Los Bronces (no otros
embalses, como el Puclaro). Las propuestas y debates sobre cómo enfrentar la crisis son reacciones dentro de su
narrativa general. En el
tablero, las narrativas de un caso van seguidas dentro de su bloque, bajo «Caso: …».

## 8. Medidas del tablero

| Medida | Definición | Estado |
|---|---|---|
| Nichos alcanzados | Nichos donde al menos 2 fuentes distintas (3 en derecha, izquierda y farándula) la publicaron. «Medios generales» no cuenta | En uso |
| Cruza nichos | 5 nichos o más, de al menos 3 grupos distintos, con voz propia (no un medio) en al menos 2 | En uso |
| Búsquedas | Día de más búsquedas de la semana en Google Trends, en veces lo que se busca «horóscopo» un día normal | En uso, con advertencias |
| Cruzó a otras comunidades | Lo mismo que «cruza nichos»: es la medida principal de alcance | En uso (antes era parte de «trascendió») |
| Se buscó / trascendió | Además de cruzar nichos, se buscó al menos tanto como la referencia | Contexto, **en revisión**: depende del término que elige la IA («Mapocho» trae búsquedas de otras cosas) |
| Inclinación | Si el tema pesa más en la derecha o en la izquierda digital. Se muestra por tema solo con 20 publicaciones o más entre los dos lados, 3 fuentes o más en cada lado y ninguna fuente con más del 25 % de lo que su lado publicó del tema; si no, el tablero dice por qué | En uso con ese criterio (28-dic). En dic-2026 casi ningún tema lo cumple: Radio Agricultura es entre 41 % y 89 % de la derecha |
| Eco en Instagram | Reacciones frente a lo que cada cuenta recibe normalmente (mediana de sus publicaciones de las 4 semanas anteriores, con 20 o más), comparado con lo que recibió el resto ese día. Cada cuenta vale uno. Desde 5 cuentas medibles; «más» o «menos» solo si saldría por casualidad menos de 1 vez en 100; si no, «sin diferencia clara», que no significa que no haya diferencia. No mide cuánta gente lo vio. Junto al eco se muestra qué parte del total pone la cuenta más grande | Con la versión 1.6 |
| Dónde apareció primero | El tablero no lo afirma: dice si ya había publicaciones al empezar la semana, si las primeras (hasta el día en que ya iban 2 fuentes) son de varios nichos o de uno solo. En ese último caso hay que abrirlas para saber si hablan del mismo hecho. Reemplaza al «nicho de entrada» | Con la versión 1.6 |
| Serie histórica | Peso de cada tema semana a semana | **Oculta** hasta tener 8 semanas completas de recolección propia (fines de enero de 2027): el histórico de GDELT falló (casi sin datos antes del 4-dic) |
| Confianza | Fuentes distintas: alta 40 o más, media 15 a 39, baja menos | En uso |
| Comparación con la semana anterior | Solo con las fuentes que publicaron las dos semanas por el mismo canal, y si pasa el control de volumen | Desde el 29-dic |

## 9. Validación y decisiones pendientes

**Umbral (Cata, 28-dic):** meta 90 % de acierto; mínimo aceptable 80 %. Bajo 80 % se revisa el prompt antes de seguir.

**Cómo se mide el acierto** (nunca IA contra IA como prueba de calidad):

1. **Temas contra personas** (herramientas/probar_temas.py, acción «Probar temas»), después de cada cambio del prompt.
2. **10 narrativas al azar por semana** (desde el 28-dic; antes 5), en la revisión de los lunes: Cata marca si el hecho es real, si el nombre es
   fiel, si la unión está bien, si el caso y el tema son correctos, si le falta algo (reacciones, seguimientos,
   prevención) y qué noticia de la semana falta en el tablero (omisiones). Se cuenta como acierto la narrativa sin
   fallas de hecho, nombre, unión, caso ni tema; las incompletas y las omisiones se anotan aparte.
3. **Una vez al mes**: 30 titulares descartados por el filtro de ruido, 10 narrativas descartadas por la IA, y el
   diagnóstico corrido dos veces con los mismos datos para medir estabilidad.

Cada medición se anota en herramientas/validacion/mediciones.json, con fecha y versión del prompt.

| Medición | Resultado al 28-dic | Umbral |
|---|---|---|
| Tema: IA contra persona A (159 titulares) | 64 % (102 de 159); sin la confusión «otros / espectáculos», 75 % | Por definir |
| Tema en medio ambiente y energía (desde la caché, 11 casos) | Medio ambiente: la IA encontró los 8 de la persona y agregó 2 más; energía: 3 de 3 | Por definir; la muestra es muy chica |
| Asunto público: IA contra persona A (150) | 77 % | Por definir |
| Acuerdo entre dos personas | Sin medir: la Persona B empieza con la pestaña «Guía Persona B» de la planilla «Validación con personas: 200 titulares» (28-dic) | Es el techo realista para la IA |
| 5 narrativas al azar (semilla 20261228) | 4 de 5 (80 %): una falla de unión (la crisis del Mapocho absorbía la imputación) | 90 % meta, 80 % mínimo |
| 10 narrativas al azar (semilla 202612282) | 8 de 10 (80 %): dos fallas de unión (dos narrativas del Mapocho separadas; MK4 y reajuste separados). 4 incompletas y 3 omisiones (agricultores, deshielos, relaves) | 90 % meta, 80 % mínimo |

**Pendiente**: que la Persona B codifique los mismos 200 titulares (techo realista; su guía ya está en la planilla); recodificar con el tema
estilo_vida los titulares que la persona A puso en «otros»; decidir si los grupos gigantes de un caso se separan por
hecho antes de la IA.

## 10. Historial de versiones

| Versión | Fecha | Cambios |
|---|---|---|
| 1.0 | 28-dic-2026 | Primera versión: reúne los criterios de config/agenda.yaml, config/correcciones_ia.yaml, el filtro de ruido y las decisiones de Cata del 10, 16, 22 y 28 de diciembre |
| 1.1 | 28-dic-2026 | Tema nuevo estilo_vida; criterio de la inclinación; «trascendió» separado en cruce de nichos (en uso) y búsquedas (contexto); serie oculta hasta fines de enero; umbral 90 % / 80 %; métodos de medición |
| 1.2 | 28-dic-2026 | Revisión de 10 narrativas de Cata: una narrativa incluye reacciones, seguimientos, análisis y prevención; leyes económicas similares van juntas (reemplaza separar bono y reajuste); un relato que menciona decisiones de pasada no es decisión; cupos propios para medio ambiente y energía (12) y otros temas (8); complemento con grupos chicos; criterio de encuestas en un caso |
| 1.3 | 28-dic-2026 | El tema fijado por el equipo manda sobre la narrativa; paralización y clausura de una faena juntas; calor e incendios solo juntos con mucha conversación de los dos; debate minero y deshielos en el caso Mapocho; 10 narrativas por semana en la medición; guía para la Persona B |
| 1.4 | 29-dic-2026 | Título fijo entre días (3 días sin aparecer = se cierra); propuestas sobre una crisis = reacciones; deshielos solo de Los Bronces en el caso Mapocho; pruebas de las decisiones del equipo (acción «Probar decisiones») y embudo de cada corrida |
| 1.5 | 29-dic-2026 | Trabajo y pensiones se une a economía; tema secundario de cada narrativa; Subsidio Eléctrico en economía (energía como secundario) |
| 1.6 | 31-dic-2026 | Eco en Instagram contra lo normal de cada cuenta, en vez de solo la suma de interacciones; se elimina el «nicho de entrada» y las flechas entre nichos; una cuenta que oculta los «me gusta» queda «sin dato», no en cero |

**Escalamiento**: lo que no calza en estas reglas va a la revisión semanal de los lunes como decisión dudosa; lo que
Cata decide se anota en config/correcciones_ia.yaml y, si cambia una regla, en este libro con una versión nueva.
