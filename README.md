# Afluentes

Observatorio interno de escucha digital de Sigue al Chungungo (FIMA). Mira qué narrativas salen de su nicho y llegan a más personas en Chile: cuántos nichos cruzan, si suben en las búsquedas de Google y con qué intensidad.

Solo usa datos agregados y fuentes públicas. Nunca identifica ni sigue a personas comunes.

## Qué hace cada día

Una acción de GitHub (`.github/workflows/diario.yml`) corre todos los días:

1. **Recolecta titulares** de las fuentes de cada nicho (`config/nichos.yaml`) con la búsqueda RSS de Google Noticias.
2. **Agrupa titulares** parecidos de la última semana en narrativas (TF-IDF + agrupamiento jerárquico).
3. **Nombra y clasifica** cada narrativa (nombre, término de búsqueda, marco) con la API de Claude. Sin clave, usa palabras clave.
4. **Consulta Google Trends** para Chile y por región (narrativas y temas fijos).
5. **Calcula** nichos alcanzados, cuadrante, confianza, trayectoria, temas fijos, vista por nicho y brechas.
6. **Escribe la lectura semanal** (los lunes).
7. **Publica el dashboard** en GitHub Pages (`site/`).

## Puesta en marcha (una sola vez)

1. **Pages:** Settings → Pages → Source: *GitHub Actions*.
2. **Clave de Claude (opcional pero recomendada):** Settings → Secrets and variables → Actions → *New repository secret*, nombre `ANTHROPIC_API_KEY`. La clave se crea en la Consola de Claude con los créditos de API del plan Team (los activa un Owner de la organización). Nunca se escribe en el código.
3. **Histórico de 3 meses:** Actions → *Histórico (3 meses)* → *Run workflow*. Tarda alrededor de una hora.
4. **Primera corrida:** Actions → *Diario* → *Run workflow*. Después corre sola cada mañana.

Si una corrida falla, GitHub avisa por correo a quien la activó.

## Ajustes

| Archivo | Qué se cambia |
|---|---|
| `config/nichos.yaml` | Nichos y sus canastas de fuentes. Las marcadas "verificar" hay que confirmarlas. |
| `config/temas_fijos.yaml` | Los 8 temas que se siguen siempre. |
| `config/marcos.yaml` | Los 7 marcos narrativos. |
| `config/ajustes.yaml` | Umbrales: nichos y búsquedas para "trascender", confianza, cantidad de narrativas, agrupación. |

## Probar sin internet

```bash
pip install -r requirements.txt
export AFLUENTES_DATOS=/tmp/af/data AFLUENTES_SITIO=/tmp/af/site
python herramientas/datos_de_ejemplo.py     # titulares y búsquedas inventados
python -m afluentes.main --sin-red          # calcula y escribe /tmp/af/site/data/latest.json
```

Para verlo, copia `site/index.html`, `app.js` y `styles.css` junto a esa carpeta `data/` y abre un servidor local (`python -m http.server`).

## Fases

- **Fase 1 (esta):** medios y sitios chilenos + Google Trends nacional y por región. La intensidad es la cobertura en medios.
- **Fase 2:** X (conteos agregados e interacción de cuentas públicas). Costo aproximado US$11 al mes.
- **Fase 3:** Instagram (hashtags y cuentas públicas) y edad aproximada del público en TikTok.

## Límites conocidos

- Google Trends se consulta con `pytrends`, que no es oficial: a veces Google lo bloquea por un día. El dashboard muestra los últimos valores y lo avisa.
- Google Noticias no indexa todos los sitios pequeños; esas fuentes aparecen como "sin datos" en el aviso.
- La agrupación automática a veces separa una misma noticia en dos grupos o junta temas distintos. Con la clave de Claude se corrige buena parte.
