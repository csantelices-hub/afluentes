/* Afluentes · dashboard estático. Lee data/latest.json (o una fecha del historial) y dibuja todo. */
(function () {
  "use strict";

  const REGIONES = [["Arica y Parinacota", 18], ["Tarapacá", 24], ["Antofagasta", 48], ["Atacama", 40], ["Coquimbo", 32],
    ["Valparaíso", 20], ["Metropolitana", 18], ["O'Higgins", 16], ["Maule", 20], ["Ñuble", 14], ["Biobío", 18],
    ["La Araucanía", 20], ["Los Ríos", 14], ["Los Lagos", 30], ["Aysén", 48], ["Magallanes", 56]];
  // «Trascendió» separado en dos (Cata, 28-dic-2026): el eje que importa es el cruce de nichos; las búsquedas son contexto.
  const CUAD = { trascendio: "Cruzó nichos y se buscó", busca: "Se buscó, pero no cruzó", burbuja: "Se quedó en su burbuja", conversa: "Cruzó nichos, poco buscada" };
  const MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
  const EXT = '<svg aria-hidden="true" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="flex:none"><path d="M14 4h6v6"/><path d="M10 14 20 4"/><path d="M20 14v6H4V4h6"/></svg>';
  const WARN = '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="flex:none;margin-top:2px"><path d="M12 3 2 21h20L12 3z"/><path d="M12 10v5"/><path d="M12 18h.01"/></svg>';

  const S = { datos: null, sel: null, nicho: null, tema: null, territorio: "", avisoCerrado: false };
  const $ = (id) => document.getElementById(id);

  // Todo texto que viene de los datos (titulares, nombres) pasa por aquí antes de ir al HTML.
  const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const url = (u) => (/^https?:\/\//i.test(u || "") ? esc(u) : "#");
  const rev = (k) => ((S.datos && S.datos.ajustes && S.datos.ajustes.en_revision) || []).includes(k);
  const REV = '<span class="xs muted" title="Esta medida se está corrigiendo">en revisión</span>';
  const tip = (t) => `<button type="button" class="tip" aria-expanded="false" aria-label="Ayuda">?<span class="tipbox" role="tooltip">${esc(t)}</span></button>`;
  // «Hoy: …» bajo el título fijo de la narrativa (continuidad entre días, 29-dic-2026).
  const fechaCorta = (iso) => { const [a, m, d] = String(iso).split("-"); return `${+d} de ${["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"][+m - 1]}${a !== String(new Date().getFullYear()) ? " de " + a : ""}`; };
  const hoyDe = (n) => (n.hoy && n.hoy !== n.nombre ? `<br><span class="xs muted">Hoy: ${esc(n.hoy)}</span>` : "");
  const nNicho = (id) => (S.datos.nichos_info[id] || { nombre: id }).nombre;
  const color = (id) => (S.datos.nichos_info[id] || { color: "#5B6672" }).color;
  const BLOQUE = { arriba: "Medio ambiente, energía y minería", otros: "Otros temas" };
  const colorBloque = (n) => (n.bloque === "arriba" ? "#2E7D5B" : "#5B6672");
  const nMarco = (id) => S.datos.marcos_info[id] || "—";
  const fechaLarga = (iso) => { const d = new Date(iso + "T12:00:00"); return `${d.getDate()} de ${MESES[d.getMonth()]}`; };
  // Con año cuando no es el año en curso (una cuenta que no publica desde 2017 no debe leerse como «desde junio»).
  const fechaAnio = (iso) => fechaLarga(iso) + (iso.slice(0, 4) !== String(new Date().getFullYear()) ? ` de ${iso.slice(0, 4)}` : "");
  const semanaDe = (iso) => { const d = new Date(iso + "T12:00:00"); const i = new Date(d); i.setDate(d.getDate() - 6); return `${fechaLarga(i.toISOString().slice(0, 10))} al ${fechaLarga(iso)}`; };
  const num = (v) => (v == null ? "—" : Number(v).toLocaleString("es-CL"));

  async function cargar(fecha) {
    const ruta = fecha ? `data/historial/${fecha}.json` : "data/latest.json";
    const r = await fetch(ruta, { cache: "no-store" });
    if (!r.ok) throw new Error("No se encontró " + ruta);
    S.datos = await r.json();
    const lista = S.datos.narrativas;
    if (!lista.find((n) => n.id === S.sel)) S.sel = lista.length ? lista[0].id : null;
    if (!S.nicho) S.nicho = "ambientalismo";
    pintar();
  }

  // Ayudas «?»: se abren al tocar (también en el celular) y se cierran al tocar fuera o con Escape.
  document.addEventListener("click", (e) => {
    const t = e.target.closest(".tip");
    document.querySelectorAll(".tip.open").forEach((x) => { if (x !== t) { x.classList.remove("open"); x.setAttribute("aria-expanded", "false"); } });
    if (t) { e.preventDefault(); e.stopPropagation(); const ab = !t.classList.contains("open"); t.classList.toggle("open", ab); t.setAttribute("aria-expanded", String(ab)); }
  }, true);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") document.querySelectorAll(".tip.open").forEach((x) => { x.classList.remove("open"); x.setAttribute("aria-expanded", "false"); }); });

  async function iniciar() {
    $("territorio").innerHTML += REGIONES.map(([r]) => `<option value="${esc(r)}">${esc(r)}</option>`).join("");
    try {
      const fechas = await (await fetch("data/historial.json", { cache: "no-store" })).json();
      $("semana").innerHTML = fechas.map((f, i) => `<option value="${i ? esc(f) : ""}">${esc(semanaDe(f))}${i ? "" : " (última)"}</option>`).join("");
    } catch (e) { $("semana").innerHTML = '<option value="">Última semana</option>'; }
    $("semana").onchange = (e) => cargar(e.target.value);
    $("territorio").onchange = (e) => { S.territorio = e.target.value; pintarTabla(); pintarDetalle(); };
    $("imprimir").onclick = () => { document.querySelectorAll("details").forEach((d) => (d.open = true)); window.print(); };
    $("copiar").onclick = async () => {
      try { await navigator.clipboard.writeText(location.href.split("#")[0]); $("copiar").textContent = "Enlace copiado"; }
      catch (e) { $("copiar").textContent = "No se pudo copiar"; }
      setTimeout(() => ($("copiar").textContent = "Copiar enlace"), 2000);
    };
    $("csv").onclick = descargarCSV;
    try { await cargar(""); }
    catch (e) { $("lectura").innerHTML = '<h2>Todavía no hay datos</h2><p class="vacio">La primera corrida diaria aún no termina. Vuelve a mirar en unas horas.</p>'; }
  }

  function pintar() {
    const d = S.datos;
    $("actualizado").textContent = fechaLarga(d.generado);
    document.querySelectorAll(".js-minn").forEach((e) => (e.textContent = d.ajustes.trasciende.min_nichos));
    document.querySelectorAll(".js-minb").forEach((e) => (e.textContent = d.ajustes.trasciende.min_busquedas));
    pintarAvisos(); pintarKpis(); pintarLectura(); pintarAgenda(); pintarActores(); pintarMatriz(); pintarTabla(); pintarDetalle(); pintarTemas(); pintarNichos(); pintarBrechas(); pintarCuenta(); pintarSalud(); pintarUsoIA();
  }

  function elegir(id, ir) {
    S.sel = id;
    pintarMatriz(); pintarTabla(); pintarDetalle();
    if (ir) $("detalle").scrollIntoView({ behavior: "smooth" });
  }

  function pintarAvisos() {
    const a = S.datos.avisos || [];
    if (!a.length || S.avisoCerrado) { $("avisos").innerHTML = ""; return; }
    $("avisos").innerHTML = `<div class="aviso" role="status">${WARN}<div style="flex:1;min-width:0;font-size:14px"><strong>Datos incompletos o a mirar con cautela:</strong><ul>${a.map((x) => `<li>${esc(x.texto)}</li>`).join("")}</ul></div><button type="button" class="cerrar" aria-label="Cerrar aviso">×</button></div>`;
    $("avisos").querySelector(".cerrar").onclick = () => { S.avisoCerrado = true; pintarAvisos(); };
  }

  function pintarKpis() {
    const k = S.datos.kpis, d = S.datos;
    const dif = k.narrativas_previas == null ? "sin comparación todavía" : `${k.narrativas - k.narrativas_previas >= 0 ? "+" : ""}${k.narrativas - k.narrativas_previas} respecto de la semana anterior`;
    $("kpis").innerHTML = `
      <div class="kpi"><div class="small muted">Narrativas confirmadas${tip("Entre los grupos de titulares más grandes de la semana, los que la IA confirmó como una misma noticia o debate, sin mezclas ni repetidas. Se muestran las " + d.narrativas.length + " con más fuentes.")}</div><div class="num">${num(k.narrativas)}</div><div class="xs muted">${esc(dif)}</div></div>
      <div class="kpi dest"><div class="small" style="color:var(--blue2);font-weight:600">Cruzaron a otras comunidades</div><div class="num" style="color:var(--blue2)">${num(k.cruzaron != null ? k.cruzaron : k.trascendieron)}</div><div class="xs muted">${d.ajustes.trasciende.min_nichos} o más nichos de ${d.ajustes.trasciende.min_grupos || 1} o más grupos, con voces propias${rev("busquedas") ? "" : ` · ${num(k.trascendieron)} además se buscaron en Google`}</div></div>
      <div class="kpi"><div class="small muted">Temas nuevos creciendo</div><div class="num" style="color:var(--warn)">${num(k.nuevas_creciendo)}</div><div class="xs muted">no estaban la semana anterior y ya cruzan 2 o más nichos</div></div>
      <div class="kpi"><div class="small muted">Fuentes analizadas</div><div class="num">${num(k.fuentes_activas)}<span style="font-size:18px" class="muted"> de ${num(k.fuentes)}</span></div><div class="xs muted">${num(k.titulares)} titulares en ${num(k.nichos)} nichos esta semana</div></div>`;
  }

  function pintarLectura() {
    const l = S.datos.lectura || {};
    const LADO = { derecha: "Derecha", izquierda: "Izquierda" };
    const tit = (l.titulares || []).map((t) => `<li>${t.lado ? `<span class="xs" style="font-weight:600;color:${color(t.lado)}">${esc(LADO[t.lado] || t.lado)}${t.tema ? " · " + esc(t.tema) : ""}</span><br>` : ""}<a class="ext" href="${url(t.enlace)}" target="_blank" rel="noopener noreferrer">${esc(t.titulo)}${EXT}</a> <span class="muted">· ${esc(t.fuente)}</span></li>`).join("");
    const temas = (l.temas || []).map((t) => {
      const d = t.cambio == null ? "" : Math.abs(t.cambio) < 0.3 ? '<span class="xs muted">=</span>' : `<span class="xs" style="color:${t.cambio > 0 ? "var(--blue2)" : "var(--warn)"}">${t.cambio > 0 ? "▲" : "▼"} ${Math.abs(t.cambio).toFixed(1)}</span>`;
      return `<tr><td style="font-weight:600">${esc(t.tema)}</td><td>${Number(t.peso).toLocaleString("es-CL", { maximumFractionDigits: 1 })} % ${d}</td><td class="small">${rev("inclinacion") ? REV : esc(t.lado)}</td><td class="small">${esc(t.actor || "—")}</td></tr>`;
    }).join("");
    const an = (l.analisis || []).map((p) => `<h3 style="font-size:15px;margin:14px 0 4px">${esc(p.titulo)}</h3><p style="margin:0">${esc(p.texto)}</p>`).join("");
    $("lectura").innerHTML = `
      <div class="fila"><h2>Lectura de la semana</h2><span class="xs muted">${l.por === "ia" ? "Redactada con IA a partir de los datos" : "Lectura automática a partir de los datos"}${l.fecha ? " · " + esc(fechaLarga(l.fecha)) : ""}</span></div>
      ${(l.puntos || []).length ? `<ol>${l.puntos.map((p) => `<li>${esc(p)}</li>`).join("")}</ol>` : '<p class="vacio">Aún no hay lectura para esta semana.</p>'}
      ${temas ? `<div class="tabla"><table style="min-width:560px"><thead><tr><th>Tema de la semana</th><th>Peso<br><span class="sub">vs. semana anterior</span></th><th>Entre lados</th><th>Actor más nombrado</th></tr></thead><tbody>${temas}</tbody></table></div>` : ""}
      ${tit ? `<div class="caja"><div class="small muted" style="font-weight:600;margin-bottom:6px">Cómo lo titula cada lado</div><ul>${tit}</ul></div>` : ""}
      ${an ? `<details class="analisis"><summary>Ver minuta completa</summary>${an}</details>` : ""}`;
  }

  // Posición en la matriz: los umbrales quedan justo en la mitad de cada eje.
  // Escalas de la matriz: X lineal (nichos alcanzados, de 0 al total); Y logarítmica (búsquedas en veces la
  // referencia «horóscopo», del mínimo que se muestra al máximo). Sin dato de búsquedas no es cero: va en una franja aparte, abajo.
  function totNichos() { const fuera = S.datos.ajustes.nichos_sin_alcance || []; return Object.keys(S.datos.nichos_info).filter((k) => !fuera.includes(k)).length; }
  function posX(n) { return Math.max(3, Math.min(97, (100 * (n || 0)) / totNichos())); }
  function maxB() { return S.datos.ajustes.trasciende.max_busquedas || 20; }
  function minB() { return S.datos.ajustes.trasciende.min_volumen || 0.1; }
  function fracY(b) { return Math.log(Math.max(minB(), Math.min(b, maxB())) / minB()) / Math.log(maxB() / minB()); }
  function fmtB(b) { return "×" + String(b).replace(".", ","); }
  function posY(b) { return 100 - Math.max(4, Math.min(96, 100 * fracY(b))); }

  function pintarMatriz() {
    const narr = S.datos.narrativas;
    const maxF = Math.max(1, ...narr.map((n) => n.fuentes || 0));
    let lineas = "", fantasmas = "", burbujas = "", banda = "";
    narr.forEach((n) => {
      const sinDato = n.busquedas == null;
      const x = posX(n.n_nichos), y = sinDato ? 50 : posY(n.busquedas), d = Math.round(14 + 34 * Math.sqrt((n.fuentes || 0) / maxF)), c = colorBloque(n);
      if (!n.nueva && n.cuadrante_previo && !sinDato && n.busquedas_previas != null) {
        const px = posX(n.nichos_previos), py = posY(n.busquedas_previas);
        if (Math.abs(px - x) + Math.abs(py - y) > 2) {
          lineas += `<line x1="${px}" y1="${py}" x2="${x}" y2="${y}" stroke="#8A96A3" stroke-width="1.5" stroke-dasharray="4 4" vector-effect="non-scaling-stroke"/>`;
          fantasmas += `<span class="fantasma" aria-hidden="true" style="left:${px}%;top:${py}%"></span>`;
        }
      }
      const on = n.id === S.sel;
      const boton = `<button type="button" class="burbuja${on ? " on" : ""}" data-id="${esc(n.id)}" aria-pressed="${on}" aria-label="Ver detalle: ${esc(n.nombre)}" style="left:${x}%;top:${y}%"><span class="c" style="width:${d}px;height:${d}px;background:${c}4D;border-color:${c};border-style:${n.nueva ? "dashed" : "solid"}"></span><span class="t">${esc(corto(n.nombre))}</span></button>`;
      if (sinDato) banda += boton; else burbujas += boton;
    });
    const bloques = Object.keys(BLOQUE).filter((b) => narr.some((n) => n.bloque === b));
    const leyenda = `<div class="leyenda">${bloques.map((b) => `<span class="p"><i style="background:${colorBloque({ bloque: b })}"></i>${esc(BLOQUE[b])}</span>`).join("")}<span class="muted">Borde punteado = tema nuevo</span><span class="muted">Línea punteada = recorrido desde la semana anterior</span><span class="muted">Tamaño = cantidad de fuentes</span></div>`;
    const grupos = ["busca", "trascendio", "burbuja", "conversa"].map((q) => {
      const items = narr.filter((n) => n.cuadrante === q);
      return `<div class="cuadlista${q === "trascendio" ? " tr" : ""}"><div class="small" style="font-weight:600;color:${q === "trascendio" ? "var(--blue2)" : "var(--muted)"}">${CUAD[q]}</div><div class="pills" style="margin-top:8px">${items.length ? items.map((n) => `<button type="button" class="pildora" data-id="${esc(n.id)}" style="border-color:${colorBloque(n)};${n.id === S.sel ? `background:${colorBloque(n)};color:#fff` : ""}">${esc(corto(n.nombre))}</button>`).join("") : '<span class="xs muted">Ninguna esta semana</span>'}</div></div>`;
    }).join("");
    const tot = totNichos(), mN = S.datos.ajustes.trasciende.min_nichos, mB = S.datos.ajustes.trasciende.min_busquedas;
    const corteX = Math.round((100 * mN) / tot), corteY = Math.round(100 - 100 * fracY(mB));
    const ticksX = [0, mN, Math.round(tot / 2) > mN ? Math.round(tot / 2) : null, tot].filter((v) => v != null)
      .map((v) => `<span style="left:${(100 * v) / tot}%">${v}</span>`).join("");
    const ticksY = [minB(), mB, 10, maxB()].filter((v, i, a) => v <= maxB() && a.indexOf(v) === i)
      .map((v) => `<span class="tick-y" aria-hidden="true" style="top:${posY(v)}%">${fmtB(v)}</span>`).join("");
    $("matriz").innerHTML = `
      <div class="fila"><h2>¿Qué trascendió esta semana?${tip("Cada punto es una narrativa. A la derecha, cruza más nichos; arriba, se busca más en Google. El tamaño es la cantidad de fuentes y la línea punteada muestra dónde estaba la semana anterior. Los ejes tienen números: abajo, nichos alcanzados; a la izquierda, búsquedas en veces lo que se busca «horóscopo» un día normal.")}</h2><span class="small muted">Elige una narrativa para ver su detalle</span></div>
      ${rev("busquedas") || rev("trascendio") ? '<p class="xs muted" style="margin:0">La altura (búsquedas en Google) es solo contexto: depende del término que eligió la IA y puede incluir búsquedas de otra cosa. Lo que se puede leer es el cruce entre nichos (izquierda a derecha).</p>' : ""}
      ${narr.length ? `<div class="m-desk" style="display:flex;flex-direction:column;gap:8px"><div class="matriz"><div class="eje-y">Se busca en Google →</div><div style="flex:1;min-width:0;display:flex;flex-direction:column;gap:8px">
        <div class="plano" style="grid-template-columns:${corteX}% minmax(0,1fr);grid-template-rows:minmax(0,1fr) ${100 - corteY}%"><div class="cuad">${CUAD.busca}</div><div class="cuad tr">${CUAD.trascendio}</div><div class="cuad bl">${CUAD.burbuja}</div><div class="cuad br">${CUAD.conversa}</div>
        <svg aria-hidden="true" viewBox="0 0 100 100" preserveAspectRatio="none" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none">${lineas}</svg>${ticksY}${fantasmas}${burbujas}</div>
        ${banda ? `<div class="banda"><span class="xs muted">Sin dato de búsquedas</span>${banda}</div>` : ""}
        <div class="ticks-x" aria-hidden="true">${ticksX}</div>
        <div class="small muted" style="text-align:center;font-weight:600">Cruza nichos →</div>${leyenda}</div></div></div>
        <div class="m-mob" style="flex-direction:column;gap:14px">${grupos}${leyenda}</div>` : '<p class="vacio">Todavía no hay suficientes titulares para detectar narrativas.</p>'}`;
    $("matriz").querySelectorAll("[data-id]").forEach((b) => (b.onclick = () => elegir(b.dataset.id, true)));
  }

  const LECTURA = { mas: "más de lo habitual", sin_diferencia: "sin diferencia clara", menos: "menos de lo habitual" };
  const pct = (x) => `${Math.round(100 * x)}\u00a0%`;

  // De dónde se puede decir que apareció: nunca un origen que los datos no muestran (metricas.aparicion).
  function textoAparicion(n) {
    const a = n.aparicion;
    if (!a || !a.fecha) return "";
    const donde = a.nichos.length > 3 ? `${a.nichos.length} distintos` : a.nichos.map(nNicho).join(", "), dia = fechaLarga(a.fecha);
    if (a.estado === "ya_circulaba") return `Ya había publicaciones el primer día de la semana que miramos (${dia}): no se puede saber dónde apareció primero.`;
    if (a.estado === "varios") return `Las primeras publicaciones que tenemos, hasta el ${dia}, son de varios nichos (${donde}): no se puede saber dónde apareció primero.`;
    // Ni siquiera aquí se afirma un origen: el 31-dic-2026 el único caso eran dos notas de otros hechos parecidos.
    return `Las primeras publicaciones que tenemos, hasta el ${dia}, son de ${donde}. Para decir que apareció primero ahí hay que abrirlas y ver si hablan del mismo hecho.`;
  }

  // Eco: reacciones frente a lo que cada cuenta recibe normalmente (eco.de_narrativa).
  function celdaEco(n, detalle) {
    const e = n.eco;
    if (!e) return '<span class="muted">sin dato</span>';
    if (e.estado === "sin_instagram") return '<span class="muted">sin publicaciones en Instagram</span>';
    const cab = e.estado === "medido"
      ? (e.lectura === "sin_diferencia"
        // La cifra suelta engaña si puede ser casualidad: en la tabla no va; en el detalle, con su explicación.
        ? `<span${detalle ? "" : ' class="muted"'}>${LECTURA[e.lectura]}${detalle ? ` con lo habitual (salió ${fmtB(e.valor)}, pero con ${e.medidas} cuentas eso puede ser casualidad)` : ""}</span>`
        : `<span style="font-weight:600">${fmtB(e.valor)} · ${LECTURA[e.lectura]}</span>`)
      : '<span class="muted">pocas cuentas para medir</span>';
    return `${cab}<br><span class="xs muted">${e.cuentas} ${e.cuentas === 1 ? "cuenta" : "cuentas"} · ${num(n.interacciones)} reacciones${e.mayor && e.cuentas > 1 ? `, ${pct(e.mayor.parte)} de ${esc(e.mayor.fuente)}` : e.mayor ? ` de ${esc(e.mayor.fuente)}` : ""}</span>`;
  }

  function corto(t) { return t.length > 34 ? t.slice(0, 32).replace(/\s+\S*$/, "") + "…" : t; }

  function pintarTabla() {
    const narr = S.datos.narrativas, reg = S.territorio, tot = Object.keys(S.datos.nichos_info).length;
    const filas = narr.map((n, i) => {
      const b = reg ? (n.regiones || {})[reg] : n.busquedas;
      const flecha = n.nueva ? "Nueva" : n.tendencia;
      const nuevoBloque = n.bloque && (i === 0 || narr[i - 1].bloque !== n.bloque);
      const sep = nuevoBloque
        ? `<tr class="bloque"><td colspan="8" class="small" style="font-weight:600;background:#F1F3F5">${esc(BLOQUE[n.bloque] || "")}</td></tr>` : "";
      // Hechos distintos de un mismo caso van seguidos, bajo el nombre del caso (decisión de Cata, 28-dic-2026).
      const delCaso = n.caso ? narr.filter((x) => x.caso === n.caso) : [];
      const casoAca = delCaso.filter((x) => x.bloque === n.bloque).length;
      const cab = n.caso && (nuevoBloque || i === 0 || narr[i - 1].caso !== n.caso)
        ? `<tr class="caso"><td colspan="8" class="small" style="font-weight:600;padding-left:14px;border-left:4px solid var(--blue2)">Caso: ${esc(n.caso)} <span class="muted" style="font-weight:400">· ${delCaso.length} narrativas${delCaso.length > casoAca ? `, ${delCaso.length - casoAca} en el otro bloque` : ""}</span></td></tr>` : "";
      return `${sep}${cab}<tr class="${n.id === S.sel ? "sel" : ""}">
        <td${n.caso ? ' style="padding-left:14px;border-left:4px solid var(--blue2)"' : ""}><button type="button" class="linknar" data-id="${esc(n.id)}" aria-pressed="${n.id === S.sel}">${esc(n.nombre)}</button>${hoyDe(n)}</td>
        <td><details><summary>${n.n_nichos} de ${tot}</summary><ul>${n.nichos.length ? n.nichos.map((x) => `<li>${esc(nNicho(x))}</li>`).join("") : "<li>Ninguno con 2 fuentes o más</li>"}</ul></details></td>
        <td>${b == null ? `<span class="muted">${!reg && n.sin_volumen ? "pocas búsquedas" : "sin dato"}</span>` : reg ? b : fmtB(b) + (b >= (S.datos.ajustes.trasciende.max_busquedas || 1e9) ? " o más" : "") + (n.busquedas_nuevo ? ' <span class="xs muted">(nuevo)</span>' : "")}${!reg && n.busquedas_viejas ? ' <span class="xs muted">(dato anterior)</span>' : ""}</td>
        <td>${num(n.intensidad)}${n.vistas ? `<br><span class="xs muted">${num(n.vistas)} vistas YouTube</span>` : ""}</td>
        <td>${celdaEco(n)}</td>
        <td>${esc(nMarco(n.marco))}</td>
        <td><span class="conf-${esc(n.confianza)}">${esc(n.confianza)}</span> <span class="muted">· ${n.fuentes} fuentes</span></td>
        <td><span class="t-${esc(flecha)}">${esc(flecha)}</span></td></tr>`;
    }).join("");
    $("narrativas").innerHTML = `
      <div class="fila"><h2>Narrativas transversales</h2><span class="small muted">Primero medio ambiente, energía y minería; dentro de cada bloque, de más a menos publicaciones. Los hechos distintos de un mismo caso van seguidos, bajo el nombre del caso. Clic en el nombre para ver su detalle; en el número de nichos para ver cuáles</span></div>
      <div class="tabla"><table><thead><tr>
        <th>Narrativa</th>
        <th>Nichos${tip("En cuántos nichos apareció la narrativa, contando solo los nichos donde la mencionan al menos 2 fuentes distintas de su canasta.")}</th>
        <th>${reg ? "Búsquedas en " + esc(reg) + tip("Índice de Google Trends por región, de 0 a 100: 100 es la región donde el tema pesó más dentro de lo que se busca allí.") + '<br><span class="sub">peso en la región</span>' : "Búsquedas" + tip("El día de más búsquedas en Google Chile de la última semana, en veces lo que se busca «horóscopo» un día normal: ×1 es lo mismo, ×5 es cinco veces más. «Nuevo»: antes casi no se buscaba. «Pocas búsquedas»: menos de un décimo de la referencia.") + '<br><span class="sub">veces «horóscopo»</span>'}</th>
        <th>Intensidad${tip("Cuántas publicaciones (titulares, videos y posts) hablaron de la narrativa en la semana.")}<br><span class="sub">publicaciones</span></th>
        <th>Eco en Instagram${tip("Cuánto reaccionó la gente («me gusta» y comentarios) frente a lo que cada cuenta recibe normalmente esos mismos días. ×1 es lo normal; ×2, el doble. Cada cuenta vale lo mismo, sea grande o chica. Dice «más» o «menos» solo si es muy difícil que sea casualidad; con pocas cuentas, una diferencia real puede no notarse. No mide cuánta gente lo vio ni si está de acuerdo.")}<br><span class="sub">veces lo normal de cada cuenta</span></th>
        <th>Marco principal${tip("La forma en que más se contó la narrativa: economía, salud, identidad local, seguridad, interés humano, humor o soluciones.")}</th>
        <th>Confianza${tip("Cuántas fuentes distintas mencionaron la narrativa. Alta: " + S.datos.ajustes.confianza.alta + " o más. Media: " + S.datos.ajustes.confianza.media + " a " + (S.datos.ajustes.confianza.alta - 1) + ". Baja: menos, mirar con cautela.")}</th>
        <th>Vs. semana anterior</th></tr></thead><tbody>${filas || '<tr><td colspan="8" class="vacio">Sin narrativas esta semana.</td></tr>'}</tbody></table></div>`;
    $("narrativas").querySelectorAll("[data-id]").forEach((b) => (b.onclick = () => elegir(b.dataset.id, true)));
  }

  const tono = (v) => (v == null ? "#F1F3F5" : v > 80 ? "#1D4BA8" : v > 60 ? "#4F80DA" : v > 40 ? "#85A9E8" : v > 20 ? "#B9CFF4" : "#E3ECFB");

  function pintarDetalle() {
    const n = S.datos.narrativas.find((x) => x.id === S.sel);
    if (!n) { $("detalle").innerHTML = '<h2>Detalle de la narrativa</h2><p class="vacio">Elige una narrativa en la matriz o la tabla.</p>'; return; }
    const regs = n.regiones || {}, conDato = REGIONES.filter(([r]) => regs[r] != null);
    const orden = [...conDato].sort((a, b) => regs[b[0]] - regs[a[0]]);
    const mapa = REGIONES.map(([r, h], i) => {
      const v = regs[r], marca = r === S.territorio;
      return `<div class="r"><span class="b" title="${esc(r)}: ${v == null ? "sin dato" : v}" style="height:${h}px;background:${tono(v)};border-radius:${i === 0 ? "6px 6px 0 0" : i === REGIONES.length - 1 ? "0 0 6px 6px" : "0"}${marca ? ";outline:2px solid #15202B" : ""}"></span><span class="l"${v >= 80 || marca ? ' style="font-weight:600"' : ""}>${esc(r)} · ${v == null ? "—" : v}</span></div>`;
    }).join("");
    const medios = Object.entries(n.medios_regionales || {});
    const nota = conDato.length
      ? `El término «${esc(n.busqueda)}» pesó más en ${esc(orden.slice(0, 2).map((x) => x[0]).join(" y "))}.` + (medios.length ? ` En medios regionales apareció en ${medios.map(([r, c]) => `${esc(r)} (${c})`).join(", ")}.` : " No apareció en los medios regionales de las canastas.")
      : "Google Trends no tiene datos por región para este término (puede tener pocas búsquedas).";
    const porDia = {};
    (n.recorrido || []).forEach((p) => (porDia[p.fecha] = porDia[p.fecha] || []).push(p.nicho));
    const pasos = Object.keys(porDia).sort().map((f) => `<div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px"><strong class="small" style="min-width:64px">${esc(fechaCorta(f))}</strong>${porDia[f].map((x) => `<span class="chip" style="border-left:6px solid ${color(x)}">${esc(nNicho(x))}</span>`).join("")}</div>`).join("");
    const tits = (n.titulares || []).map((t) => `<li><a class="ext" href="${url(t.enlace)}" target="_blank" rel="noopener noreferrer">${esc(t.titulo)}${EXT}</a> <span class="muted">· ${esc(t.fuente)} (${esc(nNicho(t.nicho))})</span></li>`).join("");
    $("detalle").innerHTML = `
      <div class="det-cab"><div style="display:flex;flex-direction:column;gap:4px"><div class="sobre">Detalle de la narrativa</div><h2 style="font-size:26px">${esc(n.nombre)}</h2>${n.hoy && n.hoy !== n.nombre ? `<p style="margin:0;font-size:15px"><strong>Hoy:</strong> ${esc(n.hoy)}</p>` : ""}${n.desde ? `<p class="xs muted" style="margin:0">En el tablero desde el ${esc(fechaCorta(n.desde))}${n.dias_activa > 1 ? ` · ${n.dias_activa} días` : ""}${n.volvio_de ? " · ya había aparecido antes" : ""}</p>` : ""}
        <p class="small muted" style="margin:0">${n.caso ? "Caso: " + esc(n.caso) + " (" + S.datos.narrativas.filter((x) => x.caso === n.caso).length + " narrativas) · " : ""}${n.resumen ? esc(n.resumen) + " · " : ""}${n.tema && n.tema !== "otros" ? "Tema: " + esc(((S.datos.agenda || {}).temas || []).find((t) => t.id === n.tema)?.nombre || n.tema) + (n.tema_secundario ? " (también " + esc(((S.datos.agenda || {}).temas || []).find((t) => t.id === n.tema_secundario)?.nombre || n.tema_secundario) + ")" : "") + " · " : ""}Marco: ${esc(nMarco(n.marco))} · ${CUAD[n.cuadrante]} · búsqueda en Google: «${esc(n.busqueda || "—")}»${n.grupos ? ` · grupos de nichos: ${n.grupos.length} de 5 · nichos con voces propias: ${(n.nichos_con_voces || []).length}` : ""}</p></div>
        <label class="campo">Narrativa <select id="selnar">${S.datos.narrativas.map((x) => `<option value="${esc(x.id)}"${x.id === n.id ? " selected" : ""}>${esc(corto(x.nombre))}</option>`).join("")}</select></label></div>
      <div class="det-cuerpo">
        <div style="display:flex;flex-direction:column;gap:8px;flex:none"><div style="font-weight:600">Búsquedas por región${tip("Índice de Google Trends por región en los últimos 7 días, de 0 a 100: 100 es la región donde el tema pesó más dentro de lo que se busca. No es la cantidad de búsquedas ni depende de la población.")}</div>
          <div class="xs muted">Mapa esquemático, de norte a sur</div><div class="mapa" role="img" aria-label="Índice de búsqueda por región de norte a sur">${mapa}</div>
          <div style="display:flex;flex-direction:column;gap:4px;margin-top:8px"><div class="escala">${["#E3ECFB", "#B9CFF4", "#85A9E8", "#4F80DA", "#1D4BA8"].map((c) => `<span style="background:${c}"></span>`).join("")}</div><div class="xs muted" style="display:flex;justify-content:space-between;width:220px"><span>0</span><span>índice</span><span>100</span></div></div></div>
        <div class="det-der">
          <div class="grid2"><div><div class="small" style="font-weight:600;color:var(--blue2)">Donde más se buscó</div><div>${conDato.length ? esc(orden.slice(0, 3).map((x) => x[0]).join(" · ")) : "—"}</div></div>
            <div><div class="small muted" style="font-weight:600">Donde menos se buscó</div><div>${conDato.length ? esc(orden.slice(-3).reverse().map((x) => x[0]).join(" · ")) : "—"}</div></div></div>
          <div class="caja" style="font-size:14px"><strong>Lectura:</strong> ${nota}</div>
          <div style="display:flex;flex-direction:column;gap:10px"><div style="font-weight:600">Cuándo apareció en cada nicho${tip("Primer día en que la publicó alguna fuente de cada nicho alcanzado, dentro de la semana. Que un nicho aparezca después de otro no prueba que el tema haya pasado de uno a otro.")}</div>
            <div style="display:flex;flex-direction:column;gap:8px">${pasos || '<span class="vacio">Todavía no alcanza ningún nicho con 2 fuentes.</span>'}</div>
            ${(n.actores || []).length ? `<p class="small" style="margin:0"><strong>De quién se habla:</strong> ${n.actores.map((a) => `${esc(a.nombre)} (${a.menciones})`).join(" · ")}</p>` : ""}
            <p class="small muted" style="margin:0">${esc(textoAparicion(n))} ${n.fuentes} fuentes distintas, ${n.intensidad} titulares esta semana (${n.intensidad_previa} la anterior).</p></div>
          <div style="display:flex;flex-direction:column;gap:8px"><div style="font-weight:600">Titulares</div><ul style="margin:0;padding-left:18px;font-size:14px;display:flex;flex-direction:column;gap:4px">${tits || '<li class="muted">Solo hay publicaciones de Instagram, que se cuentan pero cuyo texto no se muestra.</li>'}</ul></div>
          <div class="grid2"><div style="display:flex;flex-direction:column;gap:8px"><div style="font-weight:600">Cuentas principales en Instagram${tip("Cuentas públicas de las canastas que más interacción tuvieron con esta narrativa. Nunca personas comunes.")}</div>
            ${n.eco && n.eco.estado !== "sin_instagram" ? `<p class="small" style="margin:0"><strong>Eco:</strong> ${celdaEco(n, true)}</p>` : ""}
            ${(n.cuentas || []).length ? n.cuentas.map((c) => `<div style="display:flex;flex-direction:column;gap:2px;border-bottom:1px solid var(--line2);padding-bottom:8px"><a class="ext" href="${url(c.enlace)}" target="_blank" rel="noopener noreferrer" style="font-weight:600;font-size:14px">${esc(c.fuente)}${EXT}</a><span class="small muted">${esc(nNicho(c.nicho))} · ${num(c.interacciones)} interacciones en ${c.posts} ${c.posts === 1 ? "post" : "posts"}</span></div>`).join("") : '<span class="small muted">Ninguna cuenta de Instagram de las canastas habló de esto esta semana.</span>'}</div>
            <div class="pronto"><strong>Edad del público</strong><br>La edad de quienes siguen @siguealchungungo está en «Nuestra cuenta». La edad del público general de un tema (TikTok) llega en una fase posterior. Las cuentas de X llegan en la Fase 2.</div></div></div>`;
    $("selnar").onchange = (e) => elegir(e.target.value, false);
  }

  function linea(vals, c) {
    if (!vals || vals.length < 2) return '<div class="xs muted" style="height:40px;display:flex;align-items:center">Sin serie todavía</div>';
    const max = Math.max(100, ...vals), paso = 144 / (vals.length - 1);
    const pts = vals.map((v, i) => `${(4 + i * paso).toFixed(1)},${(36 - (v / max) * 32).toFixed(1)}`).join(" ");
    return `<svg aria-hidden="true" viewBox="0 0 152 40" style="width:100%;height:40px"><polyline points="${pts}" fill="none" stroke="${c}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
  }

  function pintarTemas() {
    const ts = S.datos.temas_fijos || [];
    $("temas").innerHTML = `
      <div class="fila"><h2>Temas fijos${tip("Temas que Afluentes sigue siempre, aunque esa semana nadie hable de ellos. La línea muestra el índice de búsquedas de las últimas 8 semanas; la flecha, el cambio respecto de la semana anterior.")}</h2><span class="small muted">Últimas 8 semanas · índice de búsquedas</span></div>
      <div class="temas">${ts.map((t) => {
        const d = t.indice != null && t.anterior != null ? t.indice - t.anterior : null;
        const tr = d == null ? "flat" : d >= 3 ? "up" : d <= -3 ? "down" : "flat";
        const c = { up: "#1D5FD1", down: "#B4440B", flat: "#5B6672" }[tr], fl = { up: "▲", down: "▼", flat: "=" }[tr];
        return `<div class="tema"><div style="font-weight:600;font-size:14px">${esc(t.nombre)}</div>${linea(t.semanas_busqueda && t.semanas_busqueda.length ? t.semanas_busqueda : null, c)}
          <div class="xs muted" style="display:flex;justify-content:space-between;gap:6px"><span>Índice ${t.indice == null ? "—" : t.indice} ${d == null ? "" : `<strong style="color:${c}">${fl} ${d > 0 ? "+" : ""}${d}</strong>`}</span><span>${t.titulares} titulares · ${t.nichos.length} nichos</span></div></div>`;
      }).join("")}</div>`;
  }

  function pintarNichos() {
    const ns = S.datos.nichos || [], n = ns.find((x) => x.id === S.nicho) || ns[0];
    if (!n) return;
    const puente = S.datos.fuentes_puente || [];
    $("nichos").innerHTML = `
      <h2>Vista por nicho${tip("Elige un nicho para ver qué narrativas circulan dentro de él esta semana, con qué marco y cuántas fuentes de su canasta se analizaron.")}</h2>
      <div class="pills" role="group" aria-label="Elegir nicho">${ns.map((x) => `<button type="button" class="pill" data-n="${esc(x.id)}" aria-pressed="${x.id === n.id}">${esc(x.nombre)}</button>`).join("")}</div>
      <div class="small muted">Fuentes con titulares esta semana: <strong style="color:var(--ink)">${n.fuentes_activas} de ${n.fuentes_canasta}</strong>${n.fuentes_caidas ? ` · ${n.fuentes_caidas} sin datos en la última recolección` : ""} · ${n.titulares} titulares${n.fuentes_canasta === 0 ? " · este nicho aún no tiene fuentes web (se mide desde la Fase 2)" : ""}</div>
      <div class="tarjetas">${n.temas.length ? n.temas.map((t, i) => `<button type="button" class="tarjeta" data-id="${esc(t.id)}" style="text-align:left;background:#fff;cursor:pointer;font:inherit;color:inherit"><span class="xs muted">#${i + 1}</span><span style="font-weight:600">${esc(t.nombre)}</span><span class="small muted">Marco: ${esc(nMarco(t.marco))} · ${t.menciones} menciones</span></button>`).join("") : '<p class="vacio">Ninguna de las narrativas principales apareció en este nicho.</p>'}</div>
      ${puente.length ? `<div class="caja"><div class="small" style="font-weight:600;margin-bottom:6px">Fuentes puente${tip("Fuentes que aparecen en varias de las narrativas que cruzaron muchos nichos esta semana. Sirven para ver quién conecta conversaciones.")}</div><div class="small">${puente.map((p) => `${esc(p.fuente)} <span class="muted">(${esc(nNicho(p.nicho))}, ${p.narrativas})</span>`).join(" · ")}</div></div>` : ""}`;
    $("nichos").querySelectorAll("[data-n]").forEach((b) => (b.onclick = () => { S.nicho = b.dataset.n; pintarNichos(); }));
    $("nichos").querySelectorAll(".tarjeta[data-id]").forEach((b) => (b.onclick = () => elegir(b.dataset.id, true)));
  }

  function pintarBrechas() {
    const b = S.datos.brechas || { afuera: [], adentro: [] };
    const lista = (xs) => (xs.length ? xs.map(esc).join(" · ") : '<span class="muted">Ninguna esta semana</span>');
    $("brechas").innerHTML = `<h2 style="font-size:20px">Brechas${tip("Afuera: narrativas que cruzan 4 o más nichos y no aparecen en las fuentes ambientalistas. Adentro: narrativas fuertes en el ambientalismo que no salen de 2 nichos.")}</h2>
      <div class="grid2" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:20px">
        <div><div class="small" style="font-weight:600;color:var(--warn)">Grande afuera, ausente en el ambientalismo</div><div style="font-size:14px;line-height:1.6">${lista(b.afuera)}</div></div>
        <div><div class="small" style="font-weight:600;color:var(--blue2)">Grande adentro, no sale de la burbuja</div><div style="font-size:14px;line-height:1.6">${lista(b.adentro)}</div></div></div>`;
  }

  function barra(obj, colores) {
    const ks = Object.keys(obj || {});
    if (!ks.length) return '<span class="xs muted">Sin datos</span>';
    return `<div style="display:flex;height:28px;border-radius:8px;overflow:hidden;font-size:12px;font-weight:600">${ks.map((k, i) => obj[k] >= 1 ? `<span title="${esc(k)}: ${obj[k]}%" style="width:${obj[k]}%;background:${colores[i % colores.length]};color:${i < 3 ? "#fff" : "#15202B"};display:flex;align-items:center;justify-content:center;overflow:hidden;white-space:nowrap">${obj[k] >= 8 ? esc(k) : ""}</span>` : "").join("")}</div>
      <div class="xs muted" style="display:flex;flex-wrap:wrap;gap:4px 12px">${ks.map((k) => `<span>${esc(k)}: ${obj[k]}%</span>`).join("")}</div>`;
  }

  function pintarAgenda() {
    const ag = S.datos.agenda;
    if (!ag || !ag.temas) { $("agenda").style.display = "none"; return; }
    $("agenda").style.display = "";
    const filas = ag.temas.filter((t) => t.id !== "otros");
    if (!filas.find((t) => t.id === S.tema)) S.tema = (filas.find((t) => t.id === "medio_ambiente") || filas[0] || {}).id;
    const pct = (v) => (v == null ? "—" : `${Number(v).toLocaleString("es-CL", { maximumFractionDigits: 1 })} %`);
    const delta = (t) => {
      if (t.peso_total_previo == null) return "";
      const d = t.peso_total - t.peso_total_previo;
      if (Math.abs(d) < 0.3) return ' <span class="xs muted">=</span>';
      return ` <span class="xs" style="color:${d > 0 ? "var(--blue2)" : "var(--warn)"}">${d > 0 ? "▲" : "▼"} ${Math.abs(d).toFixed(1)}</span>`;
    };
    const barra = (v, fragil, motivo) => (rev("inclinacion") ? REV : v == null ? `<span class="xs muted">${esc(motivo ? "sin dato: " + motivo : "poco dato")}</span>` :
      `<span class="incl" role="img" aria-label="Inclinación ${v}"><i style="left:${(v + 1) * 50}%"></i></span>${fragil ? '<br><span class="xs muted">depende de un medio</span>' : ""}`);
    const tabla = filas.map((t) => `<tr class="fila-tema${t.id === S.tema ? " sel" : ""}" data-t="${esc(t.id)}" tabindex="0">
        <td style="font-weight:600">${esc(t.nombre)}</td><td>${pct(t.peso_total)}${delta(t)}</td>
        <td>${pct(t.peso.derecha)}</td><td>${pct(t.peso.izquierda)}</td><td>${pct(t.peso.ambientalismo)}</td>
        <td>${barra(t.inclinacion, t.inclinacion_fragil, t.inclinacion_motivo)}</td><td>${t.n_nichos}</td></tr>`).join("");
    const t = filas.find((x) => x.id === S.tema);
    const SOLO_IG = '<span class="xs muted">Solo hay publicaciones de Instagram, que se cuentan pero cuyo texto no se muestra.</span>';
    const lista = (xs, peso) => (xs && xs.length ? `<ul>${xs.map((a) => `<li><a class="ext" href="${url(a.enlace)}" target="_blank" rel="noopener noreferrer">${esc(a.titulo)}${EXT}</a> <span class="muted">· ${esc(a.fuente)}</span></li>`).join("")}</ul>` : peso > 0 ? SOLO_IG : '<span class="xs muted">Sin publicaciones de este tema esta semana.</span>');
    const nichosOrden = t ? Object.entries(t.peso).sort((a, b) => b[1] - a[1]) : [];
    const max = Math.max(1, ...nichosOrden.map(([, v]) => v));
    const otros = ag.otros_pct || 0;
    $("agenda").innerHTML = `
      <div class="fila"><h2>Agenda por nicho${tip("Qué parte de lo que publicó cada nicho esta semana trata de cada tema. La inclinación compara derecha e izquierda digital: a la izquierda de la raya, el tema pesa más en la izquierda; a la derecha, más en la derecha. Mide agenda, no posturas.")}</h2>
        <span class="small muted">${ag.por_ia >= 50 ? "Temas asignados con IA" : "Temas asignados por palabras clave"} · ${pct(otros)} en «otros»</span></div>
      <div class="tabla"><table style="min-width:760px"><thead><tr><th>Tema</th><th>Peso total<br><span class="sub">vs. semana anterior</span></th><th>Derecha</th><th>Izquierda</th><th>Ambientalismo</th>
        <th>Inclinación<br><span class="sub">izq. ← → der.</span></th><th>Nichos${tip("En cuántos nichos el tema aparece en suficientes fuentes distintas.")}</th></tr></thead><tbody>${tabla}</tbody></table></div>
      ${t ? `<div style="display:flex;flex-direction:column;gap:12px;border-top:1px solid var(--line);padding-top:16px">
        <div class="sobre">Cómo se cuenta: ${esc(t.nombre)}</div>
        <div class="lados">
          <div class="lado"><h3>Derecha digital · ${pct(t.peso.derecha)}</h3>${lista(t.ejemplos.derecha, t.peso.derecha)}</div>
          <div class="lado"><h3>Izquierda digital · ${pct(t.peso.izquierda)}</h3>${lista(t.ejemplos.izquierda, t.peso.izquierda)}</div>
          <div class="lado"><h3>Ambientalismo · ${pct(t.peso.ambientalismo)}</h3>${lista(t.ejemplos.ambientalismo, t.peso.ambientalismo)}</div>
        </div>
        ${tablaActores(t.actores)}
        ${grafSerie(t.id)}
        <details class="analisis"><summary>Peso del tema en los ${Object.keys(S.datos.nichos_info).length} nichos</summary><div class="barras" style="margin-top:10px">${nichosOrden.map(([n, v]) => `<span>${esc(nNicho(n))}</span><span class="b" style="width:${(100 * v) / max}%;background:${color(n)}"></span><span>${pct(v)}</span>`).join("")}</div></details>
      </div>` : ""}`;
    $("agenda").querySelectorAll("tr[data-t]").forEach((tr) => {
      const ir = () => { S.tema = tr.dataset.t; pintarAgenda(); };
      tr.onclick = ir; tr.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); ir(); } };
    });
  }

  const TIPOS = { persona: "persona", gobierno: "gobierno", congreso_justicia: "Congreso / justicia", servicio: "servicio público", partido: "partido", empresa: "empresa", organizacion: "organización" };

  function tablaActores(a) {
    if (!a || !a.total || !a.total.length) return "";
    const col = (xs) => (xs && xs.length ? `<ol style="margin:0;padding-left:20px;font-size:13px">${xs.map((x) => `<li>${esc(x.nombre)} <span class="muted">(${x.menciones})</span></li>`).join("")}</ol>` : '<span class="xs muted">Nadie destacado</span>');
    return `<div><div style="font-weight:600;font-size:14px;margin-bottom:6px">De quién se habla${tip("Personas públicas e instituciones nombradas en los titulares del tema, con cuántas publicaciones las mencionan. Solo actores de la lista config/actores.yaml; nunca personas comunes.")}</div>
      <div class="lados"><div class="lado"><h3>Derecha digital</h3>${col(a.derecha)}</div><div class="lado"><h3>Izquierda digital</h3>${col(a.izquierda)}</div><div class="lado"><h3>Ambientalismo</h3>${col(a.ambientalismo)}</div></div>
      <p class="xs muted" style="margin:6px 0 0">En todos los nichos: ${a.total.map((x) => `${esc(x.nombre)} (${x.menciones})`).join(" · ")}</p></div>`;
  }

  function pintarActores() {
    const html = actoresSemana();
    $("actores").style.display = html ? "" : "none";
    $("actores").innerHTML = html;
  }

  function pintarUsoIA() {
    const u = S.datos.uso_ia;
    if (!u) { $("usoia").innerHTML = ""; return; }
    const c = u.corrida || {}, NOM = { agenda: "temas de agenda", narrativas: "nombres de narrativas", fusion: "juntar narrativas", casos: "agrupar en casos", lectura: "minuta semanal" };
    const filas = Object.entries(c.por_tarea || {}).map(([k, v]) => `<li>${esc(NOM[k] || k)}: ${num(v.llamadas)} llamadas, ${num(v.entrada)} tokens de entrada y ${num(v.salida)} de salida</li>`).join("");
    $("usoia").innerHTML = `<summary>Uso de IA (${num(u.mes_entrada + u.mes_salida)} tokens en ${esc(u.mes)})</summary>
      <p>Última corrida: ${num(c.llamadas || 0)} llamadas a Claude, ${num(c.entrada || 0)} tokens de entrada y ${num(c.salida || 0)} de salida.${filas ? "" : " Sin uso de IA (falta la clave o no hubo nada nuevo que clasificar)."}</p>
      ${filas ? `<ul style="font-size:13px;color:var(--ink2)">${filas}</ul>` : ""}
      <p>En el mes: ${num(u.corridas_mes)} corridas, ${num(u.mes_llamadas)} llamadas. El costo en dinero se ve en la Consola de Claude (Facturación).</p>`;
  }

  function actoresSemana() {
    const xs = S.datos.actores || [];
    if (!xs.length) return "";
    const max = Math.max(1, ...xs.map((x) => x.menciones));
    const filas = xs.map((x) => {
      const der = (x.lados || {}).derecha || 0, izq = (x.lados || {}).izquierda || 0, amb = (x.lados || {}).ambientalismo || 0;
      const d = x.cambio_pct == null ? null : x.cambio_pct;
      return `<tr><td style="font-weight:600">${esc(x.nombre)}<br><span class="xs muted">${esc(TIPOS[x.tipo] || x.tipo)}</span></td>
        <td><span style="display:inline-block;height:10px;border-radius:4px;background:var(--blue);width:${Math.max(4, (90 * x.menciones) / max)}px;vertical-align:middle"></span> ${num(x.menciones)}${d == null ? (x.nuevo ? ` <span class="xs" style="color:var(--blue2)">nuevo</span>` : "") : ` <span class="xs ${d >= 0 ? "" : "muted"}" style="${d >= 0 ? "color:var(--blue2)" : ""}">${d >= 0 ? "+" : ""}${d}%</span>`}</td>
        <td>${der}</td><td>${izq}</td><td>${amb}</td></tr>`;
    }).join("");
    return `<div style="display:flex;flex-direction:column;gap:8px">
      <h2>Actores más nombrados de la semana${tip("En cuántas publicaciones de la semana aparece cada persona pública o institución, y cuántas de ellas son de fuentes de derecha, de izquierda o ambientalistas. El porcentaje compara con la semana anterior en proporción al total publicado, para que no cuente como alza que haya más fuentes.")}</h2>
      <div class="tabla"><table style="min-width:620px"><thead><tr><th>Actor</th><th>Publicaciones<br><span class="sub">vs. semana anterior</span></th><th>Derecha</th><th>Izquierda</th><th>Ambientalismo</th></tr></thead><tbody>${filas}</tbody></table></div></div>`;
  }

  // Evolución semanal del peso de un tema: total y en derecha, izquierda y ambientalismo.
  function grafSerie(tid) {
    const se = (S.datos.agenda || {}).series;
    if (!se || !se.temas || !se.temas[tid]) return "";
    if (rev("serie")) return '<p class="xs muted" style="margin:0">Evolución semanal: en revisión. Las semanas antiguas tienen muy pocos datos para comparar.</p>';
    const d = se.temas[tid], n = se.semanas.length;
    const lineas = [["total", "Todos los nichos", "#5B6672"], ["derecha", "Derecha", color("derecha")], ["izquierda", "Izquierda", color("izquierda")], ["ambientalismo", "Ambientalismo", color("ambientalismo")]];
    const vals = lineas.flatMap(([k]) => (d[k] || []).filter((v) => v != null));
    const conDato = (d.total || []).filter((v) => v != null).length;
    if (conDato < 2) return '<p class="xs muted" style="margin:0">La evolución semanal aparece cuando haya al menos dos semanas con datos (se completa al correr el histórico de 3 meses).</p>';
    const max = Math.max(5, ...vals), W = 600, H = 160, x = (i) => 46 + (i * (W - 56)) / Math.max(1, n - 1), y = (v) => H - 20 - (v / max) * (H - 30);
    const path = (arr) => { let p = "", abierto = false; (arr || []).forEach((v, i) => { if (v == null) { abierto = false; return; } p += `${abierto ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`; abierto = true; }); return p; };
    const fechas = [[0, "start"], [Math.floor((n - 1) / 2), "middle"], [n - 1, "end"]].map(([i, ancla]) => `<text x="${x(i)}" y="${H - 4}" font-size="14" fill="#4F5B67" text-anchor="${ancla}">${esc(fechaLarga(se.semanas[i]))}</text>`).join("");
    const ejes = [0, max / 2, max].map((v) => `<line x1="46" x2="${W - 10}" y1="${y(v)}" y2="${y(v)}" stroke="#EEF0F3"/><text x="40" y="${y(v) + 5}" font-size="14" fill="#4F5B67" text-anchor="end">${Math.round(v)}%</text>`).join("");
    return `<div><div style="font-weight:600;font-size:14px;margin-bottom:4px">Evolución semanal del peso del tema${tip("Qué parte de lo publicado cada semana trata de este tema, en todos los nichos y en cada lado. Las semanas sin suficientes publicaciones quedan en blanco.")}</div>
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;max-width:640px;height:auto" role="img" aria-label="Evolución semanal del tema">${ejes}${lineas.map(([k, , c]) => `<path d="${path(d[k])}" fill="none" stroke="${c}" stroke-width="${k === "total" ? 1.5 : 2.5}" ${k === "total" ? 'stroke-dasharray="4 3"' : ""} stroke-linejoin="round" stroke-linecap="round"/>`).join("")}${fechas}</svg>
      <div class="leyenda" style="border:0;padding:0">${lineas.map(([, nom, c]) => `<span class="p"><i style="background:${c}"></i>${esc(nom)}</span>`).join("")}</div></div>`;
  }

  function pintarCuenta() {
    const c = S.datos.cuenta_propia;
    const activa = S.datos.cuenta_propia_activa !== false;
    $("cuenta").style.display = activa || c ? "" : "none";
    document.querySelectorAll('a.navlink[href="#cuenta"]').forEach((a) => { a.style.display = activa || c ? "" : "none"; });
    if (!activa && !c) return;
    if (!c) {
      $("cuenta").innerHTML = '<h2>Nuestra cuenta</h2><p class="vacio">Instagram de @siguealchungungo todavía no está conectado (falta el token de la API de Meta).</p>';
      return;
    }
    const m = c.metricas || {};
    const cifra = (k, etiqueta) => {
      const v = (m[k] || {}).semana, a = (m[k] || {}).anterior;
      const d = v != null && a ? Math.round((100 * (v - a)) / a) : null;
      return `<div class="kpi"><div class="small muted">${etiqueta}</div><div class="num">${num(v)}</div><div class="xs muted">${d == null ? "últimos 7 días" : `${d >= 0 ? "+" : ""}${d}% vs. semana anterior`}</div></div>`;
    };
    const GEN = { F: "Mujeres", M: "Hombres", U: "Sin dato" };
    const genero = Object.fromEntries(Object.entries(c.genero || {}).map(([k, v]) => [GEN[k] || k, v]));
    const posts = (c.posts || []).map((p) => `<li style="margin-bottom:6px"><a class="ext" href="${url(p.enlace)}" target="_blank" rel="noopener noreferrer">${esc(p.texto || "(sin texto)")}${EXT}</a>
      <span class="xs muted">· ${esc(fechaLarga(p.fecha))} · ${num(p.interacciones)} interacciones${p.reach ? ` · alcance ${num(p.reach)}` : ""}${p.saved ? ` · ${num(p.saved)} guardados` : ""}${p.shares ? ` · ${num(p.shares)} compartidos` : ""}</span>
      ${p.tema || p.narrativa ? `<br><span class="xs" style="color:var(--blue2)">${p.tema ? "Tema fijo: " + esc(p.tema) : ""}${p.tema && p.narrativa ? " · " : ""}${p.narrativa ? "Narrativa de la semana: " + esc(corto(p.narrativa)) : ""}</span>` : ""}</li>`).join("");
    $("cuenta").innerHTML = `
      <div class="fila"><h2>Nuestra cuenta: @${esc(c.usuario)}${tip("Datos de la cuenta propia de Instagram, como los entrega Meta: alcance, interacción y seguidores por edad y género, siempre agregados.")}</h2><span class="small muted">${num(c.seguidores)} seguidores</span></div>
      <div class="kpis">${cifra("reach", "Alcance")}${cifra("total_interactions", "Interacciones")}${cifra("accounts_engaged", "Cuentas que interactuaron")}${cifra("views", "Visualizaciones")}</div>
      <div class="grid2" style="grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:24px">
        <div style="display:flex;flex-direction:column;gap:8px"><div style="font-weight:600">Seguidores por edad</div>${barra(c.edad, ["#1D5FD1", "#3D73D6", "#5B87DE", "#7B9EE4", "#A3B8E6", "#C3D1EE", "#DCE5F5"])}</div>
        <div style="display:flex;flex-direction:column;gap:8px"><div style="font-weight:600">Seguidores por género</div>${barra(genero, ["#1D5FD1", "#5B87DE", "#A3B8E6"])}</div></div>
      <div><div style="font-weight:600;margin-bottom:6px">Lo que mejor funcionó (últimas 4 semanas)</div>${posts ? `<ol style="margin:0;padding-left:22px;font-size:14px">${posts}</ol>` : '<p class="vacio">Sin publicaciones recientes.</p>'}</div>`;
  }

  function pintarSalud() {
    const s = S.datos.salud_fuentes || [];
    const CAN = { web: "sitio web", youtube: "YouTube", instagram: "Instagram" };
    // «error»: el canal falló al leerlo (hay que revisarlo); «poco»: se leyó bien y no trajo nada (publica poco).
    const err = s.filter((x) => (x.tipo || (x.error ? "error" : "poco")) === "error"), poco = s.filter((x) => !err.includes(x));
    const item = (x) => `<li><strong>${esc(x.fuente)}</strong> (${esc(nNicho(x.nicho))}) · ${esc(CAN[x.canal] || x.canal)} · ${x.ultimo_dato ? "último dato " + esc(fechaLarga(x.ultimo_dato)) : "nunca ha traído datos"}${x.ultima_publicacion && x.ultima_publicacion !== x.ultimo_dato ? ` · la cuenta no publica desde ${esc(fechaAnio(x.ultima_publicacion))}` : ""}${x.pausa_hasta ? ` · en pausa hasta ${esc(fechaLarga(x.pausa_hasta))}` : ""}${x.error ? ` · <span class="muted">${esc(x.error.slice(0, 90))}</span>` : ""}</li>`;
    const lista = (xs) => `<ul style="font-size:13px;color:var(--ink2)">${xs.map(item).join("")}</ul>`;
    $("salud").innerHTML = `<summary>Estado de las fuentes (${err.length ? err.length + (err.length === 1 ? " canal con error" : " canales con error") : "ninguna con error"}${poco.length ? ` · ${poco.length} sin publicaciones esta semana` : ""})</summary>
      ${err.length ? `<p><strong>Con error: hay que revisarlas.</strong> El canal falló al leerlo: dominio o cuenta mal escrita, cuenta de Instagram que no es profesional, o sitio caído o bloqueado. Se corrigen en la planilla «Fuentes de Afluentes».</p>${lista(err)}` : "<p>Ningún canal falló al leerlo.</p>"}
      ${poco.length ? `<details><summary>Publican poco (${poco.length}): se leyeron bien, pero no trajeron nada en 7 días</summary><p class="small muted">Es lo normal en organizaciones que publican de vez en cuando o en sitios que Google no indexa. No es una falla: no hay que corregirlas.</p>${lista(poco)}</details>` : ""}`;
  }

  function descargarCSV() {
    if (!S.datos) return;
    const cols = ["nombre", "hoy", "desde", "caso", "cuadrante", "n_nichos", "nichos", "busquedas", "intensidad", "interacciones", "eco", "eco_lectura", "cuenta_mayor", "parte_cuenta_mayor", "vistas", "fuentes", "confianza", "marco", "tendencia", "aparicion", "busqueda"];
    const celda = (v) => `"${String(Array.isArray(v) ? v.map(nNicho).join("; ") : v == null ? "" : v).replace(/"/g, '""')}"`;
    const de = {
      marco: (n) => nMarco(n.marco), cuadrante: (n) => CUAD[n.cuadrante], aparicion: textoAparicion,
      eco: (n) => (n.eco || {}).valor, eco_lectura: (n) => LECTURA[(n.eco || {}).lectura],
      cuenta_mayor: (n) => ((n.eco || {}).mayor || {}).fuente, parte_cuenta_mayor: (n) => ((n.eco || {}).mayor || {}).parte,
    };
    const filas = S.datos.narrativas.map((n) => cols.map((c) => celda(de[c] ? de[c](n) : n[c])).join(","));
    const blob = new Blob(["﻿" + [cols.join(","), ...filas].join("\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = `afluentes-${S.datos.generado}.csv`; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  iniciar();
})();
