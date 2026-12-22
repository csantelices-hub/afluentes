# Afluentes

Observatorio interno de escucha digital de Sigue al Chungungo (FIMA). Mira qué narrativas salen de su nicho y llegan a más personas en Chile: cuántos nichos cruzan, si suben en las búsquedas de Google y con qué intensidad.

Solo usa datos agregados y fuentes públicas. Nunca identifica ni sigue a personas comunes.

## Qué hace cada día

Una acción de GitHub (`.github/workflows/diario.yml`) corre todos los días:

1. **Recolecta publicaciones** de las fuentes de cada nicho (`config/nichos.yaml`): sitios web (RSS propio, Google Noticias o, como respaldo, el feed o sitemap del propio sitio; GDELT queda solo para reconstruir el histórico), canales de YouTube y cuentas públicas de Instagram. La cuenta propia de @siguealchungungo solo se lee si `cuenta_propia: true` en `config/ajustes.yaml` (viene apagada, ver «Seguridad»).
2. **Agrupa titulares** parecidos de la última semana en narrativas (TF-IDF + agrupamiento jerárquico).
3. **Nombra y clasifica** cada narrativa (nombre, término de búsqueda, marco) con la API de Claude. Sin clave, usa palabras clave.
4. **Consulta Google Trends** para Chile y por región (narrativas y temas fijos).
5. **Calcula** nichos alcanzados, cuadrante, confianza, trayectoria, temas fijos, vista por nicho y brechas.
6. **Escribe la lectura semanal** (los lunes).
7. **Publica el dashboard** en GitHub Pages (`site/`).

## Puesta en marcha (una sola vez)

1. **Pages:** Settings → Pages → Source: *GitHub Actions*.
2. **Clave de Claude (opcional pero recomendada):** Settings → Secrets and variables → Actions → *New repository secret*, nombre `ANTHROPIC_API_KEY`. La clave se crea en la Consola de Claude con los créditos de API del plan Team (los activa un Owner de la organización). Nunca se escribe en el código.
3. **Instagram (opcional):** ver la sección de abajo.
4. **Histórico de 3 meses:** Actions → *Histórico (3 meses)* → *Run workflow*. Tarda alrededor de una hora.
5. **Primera corrida:** Actions → *Diario* → *Run workflow*. Después corre sola cada mañana.

Si una corrida falla, GitHub avisa por correo a quien la activó.

## Conectar Instagram

Se usa la API oficial de Meta a través de la cuenta de @siguealchungungo. Como la app la usan solo quienes administran la cuenta, no necesita revisión de Meta (salvo la búsqueda por hashtag, que queda para después).

1. @siguealchungungo debe ser cuenta profesional (empresa o creador) y estar vinculada a una página de Facebook.
2. En [developers.facebook.com](https://developers.facebook.com) crea una app de tipo empresa y agrega el producto Instagram ("configuración de la API con inicio de sesión de Facebook").
3. En el Explorador de la API Graph, elige la app y genera un token con los permisos `instagram_basic`, `instagram_manage_insights`, `pages_show_list`, `pages_read_engagement` y `business_management`, entrando con la cuenta de Facebook que administra la página.
4. En el Depurador de tokens, pulsa "Extender token de acceso" (queda de 60 días). Con ese token, consulta `me/accounts`: el `access_token` de la página **no vence**. Ese es `IG_TOKEN`.
5. Consulta `{id-de-la-página}?fields=instagram_business_account`: ese id es `IG_USER_ID`.
6. Guarda ambos como secretos del repositorio (`IG_TOKEN` e `IG_USER_ID`).

Las cuentas de referentes se leen con "Business Discovery": solo funcionan las cuentas de empresa o creador. Las que fallen aparecen en "Estado de las fuentes", al final del dashboard.

## Seguridad

- El repositorio y el dashboard son **públicos**: todo lo que entra a la rama `datos` (que las acciones bajan en `data/`) y a `site/` lo puede ver cualquiera.
- Por eso las estadísticas internas de @siguealchungungo (`cuenta_propia` en `config/ajustes.yaml`) vienen apagadas, y `instagram/propia.json` está en el `.gitignore` de la rama `datos`.
- Los errores de Instagram se limpian antes de guardarse (`instagram.limpiar`): los mensajes de conexión traen la dirección de la consulta, que lleva el token.
- Los workflows solo corren por horario o a mano, nunca con aportes de terceros, así que nadie de afuera puede usar los secretos.
- Si el token se filtra: en Facebook, Configuración → Integraciones comerciales, elimina la app. Después genera uno nuevo y actualiza `IG_TOKEN`.

## Ajustes

| Archivo | Qué se cambia |
|---|---|
| Datos crudos | En la rama `datos`, no en `main` (ver `CLAUDE.md`): `git clone --depth 1 -b datos <repo> data`. |
| `config/nichos.yaml` | **Va siempre igual a la planilla** [Fuentes de Afluentes](https://claude.ai/artifact/JEUBe3zuNQ7LTZRmXmwQLf): cada cambio de fuentes se hace en los dos lados en el mismo momento (no hay copia diaria; ver `CLAUDE.md`). Nichos y sus canastas (unas 700 fuentes, con región y, cuando corresponde, postura política). Las que no traen datos aparecen en "Estado de las fuentes". |
| `config/temas_fijos.yaml` | Los 8 temas que se siguen siempre. |
| `config/marcos.yaml` | Los 7 marcos narrativos. |
| `config/agenda.yaml` | Los 18 temas de agenda y sus palabras clave (respaldo cuando no hay IA). |
| `config/actores.yaml` | Personas públicas e instituciones que se cuentan como actores. Solo figuras públicas, nunca personas comunes. |
| `config/ajustes.yaml` | Umbrales: fuentes mínimas por nicho (absoluto y proporcional), nichos y búsquedas para "trascender", confianza, agrupación y límites de recolección por servicio. |

## Probar sin internet

```bash
pip install -r requirements.txt
export AFLUENTES_DATOS=/tmp/af/data AFLUENTES_SITIO=/tmp/af/site
python herramientas/datos_de_ejemplo.py     # titulares y búsquedas inventados
python -m afluentes.main --sin-red          # calcula y escribe /tmp/af/site/data/latest.json
```

Para verlo, copia `site/index.html`, `app.js` y `styles.css` junto a esa carpeta `data/` y abre un servidor local (`python -m http.server`).

## Fases

- **Fase 1 (esta):** medios y sitios chilenos, YouTube, cuentas públicas de Instagram (y la cuenta propia, apagada por defecto), + Google Trends nacional y por región.
- **Fase 2:** X (conteos agregados e interacción de cuentas públicas). Costo aproximado US$11 al mes.
- **Fase 3:** hashtags de Instagram (requiere revisión de Meta) y edad aproximada del público en TikTok.

## Límites conocidos

- Google Trends se consulta con `pytrends`, que no es oficial: a veces Google lo bloquea por un día. El dashboard muestra los últimos valores y lo avisa.
- Google Noticias no indexa todos los sitios pequeños; esas fuentes aparecen como "sin datos" en el aviso.
- La agrupación automática a veces separa una misma noticia en dos grupos o junta temas distintos. Con la clave de Claude se corrige buena parte.
