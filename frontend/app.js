// AraucaníaAGR - Frontend offline-first.
// Flujo: formulario -> IndexedDB (estado "pendiente") -> detección de red -> POST /api/sync -> "sincronizado".
const CAMPOS = {
  productor: [["nombre", "text", 1], ["rut", "text"], ["comuna", "text"], ["telefono", "tel"]],
  predio: [["nombre", "text", 1], ["comuna", "text"], ["superficie_ha", "number", 1], ["productor_uuid", "ref:productor"]],
  cultivo: [["especie", "text", 1], ["predio_uuid", "ref:predio"], ["fecha_siembra", "date"]],
  insumo: [["nombre", "text", 1], ["tipo", "text"], ["unidad", "text", 1], ["stock", "number"]],
  labor: [["fecha", "date", 1], ["tipo", "text", 1], ["descripcion", "text"], ["predio_uuid", "ref:predio"],
          ["cultivo_uuid", "ref:cultivo"], ["insumo_uuid", "ref:insumo"], ["cantidad_insumo", "number"]],
  parametro: [["producto", "text", 1], ["cultivo", "text"], ["dosis_por_ha", "number", 1], ["unidad", "text", 1], ["validado_por", "text"]],
  revision: [["registro_uuid", "text", 1], ["resultado", "text", 1], ["observacion", "text"], ["agronomo", "text"]],
  calculo: [["producto", "text"], ["dosis_por_ha", "number"], ["superficie_ha", "number"], ["total", "number"], ["unidad", "text"]],
};
const PROD = ["predio", "cultivo", "insumo", "labor", "productor"], AGRO = ["labor", "predio", "cultivo", "insumo", "productor"];
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => "&#" + c.charCodeAt(0) + ";");
const rot = k => k.replace(/_uuid$/, "").replace(/_/g, " ");
let tab = "productor", ent = { productor: "predio", agronomo: "labor" }, enLinea = false, ocupado = false, msg = "", calc = "", calcR = null, edit = null, ses = JSON.parse(localStorage.getItem("agr_ses") || "null");

// ---------- IndexedDB (almacenamiento local persistente) ----------
const idb = new Promise((ok, ko) => {
  const r = indexedDB.open("agr", 1);
  r.onupgradeneeded = () => { r.result.createObjectStore("registros", { keyPath: "uuid" }); r.result.createObjectStore("cache", { keyPath: "key" }); };
  r.onsuccess = () => ok(r.result); r.onerror = () => ko(r.error);
});
const tx = async (s, m, f) => { const d = await idb; return new Promise((ok, ko) => { const t = d.transaction(s, m), q = f(t.objectStore(s)); t.oncomplete = () => ok(q && q.result); t.onerror = () => ko(t.error); }); };
const all = s => tx(s, "readonly", o => o.getAll());
const put = (s, v) => tx(s, "readwrite", o => o.put(v));
const get = (s, k) => tx(s, "readonly", o => o.get(k));

// ---------- Conexión y sincronización ----------
async function ping() {
  try { enLinea = (await fetch("/api/estado", { cache: "no-store", signal: AbortSignal.timeout(4000) })).ok; } catch { enLinea = false; }
  return enLinea;
}
async function refrescarCache() {
  for (const e of Object.keys(CAMPOS)) {
    const r = await fetch("/api/registros/" + e, { cache: "no-store" });
    if (r.ok) await put("cache", { key: e, filas: await r.json() });
  }
}
async function sincronizar() {
  if (ocupado) return; ocupado = true;
  try {
    if (await ping()) {
      const pend = (await all("registros")).filter(r => r.estado !== "sincronizado");
      if (pend.length) {
        const r = await fetch("/api/sync", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ registros: pend.map(({ uuid, entidad, datos, creado_en }) => ({ uuid, entidad, datos, creado_en })) }) });
        const j = r.ok ? await r.json() : { resultados: [] };
        for (const x of j.resultados) {
          const reg = pend.find(p => p.uuid === x.uuid); if (!reg) continue;
          reg.estado = x.estado === "error" ? "error" : "sincronizado"; reg.detalle = x.detalle || "";
          if (reg.estado === "sincronizado") reg.sincronizado_en = new Date().toISOString();
          await put("registros", reg);
        }
      }
      await refrescarCache();
    }
  } catch (e) { /* sin red estable: los registros siguen pendientes */ }
  ocupado = false; await render();
}

// ---------- Registro local ----------
async function guardar(e, datos) {
  await put("registros", { uuid: crypto.randomUUID(), entidad: e, datos, creado_en: new Date().toISOString(), estado: "pendiente" });
  await render(true); sincronizar();
}
const norm = r => ({ ...r.datos, uuid: r.uuid, estado: r.estado, detalle: r.detalle, creado_en: r.creado_en });
async function filas(e) {
  const loc = (await all("registros")).filter(r => r.entidad === e).map(norm);
  const srv = ((await get("cache", e)) || { filas: [] }).filas.filter(f => !loc.some(l => l.uuid === f.uuid)).map(f => ({ ...f, estado: "sincronizado" }));
  return [...loc.sort((a, b) => String(b.creado_en).localeCompare(String(a.creado_en))), ...srv];
}
async function nombres() { const m = {}; for (const e of Object.keys(CAMPOS)) for (const f of await filas(e)) m[f.uuid] = etiqueta(f); return m; }
const etiqueta = f => f.nombre || f.especie || f.tipo || f.producto || String(f.uuid).slice(0, 8);
const chip = f => `<span class="chip ${f.estado}" title="${esc(f.detalle)}">${f.estado === "pendiente" ? "Pendiente de sincronizar" : f.estado === "error" ? "Error: " + esc(f.detalle) : "Sincronizado"}</span>`;

// ---------- Vistas ----------
async function formulario(e) {
  let h = `<form id="f" data-e="${e}"><h3>${edit && edit.entidad === e ? "Editando" : "Nuevo"} registro: ${e}</h3>`;
  for (const [k, t, req] of CAMPOS[e]) {
    h += `<label>${rot(k)}${req ? " *" : ""}`;
    if (t.startsWith("ref:")) h += `<select name="${k}"><option value="">(sin asignar)</option>${(await filas(t.slice(4))).map(f => `<option value="${f.uuid}" ${edit && edit.datos[k] === f.uuid ? "selected" : ""}>${esc(etiqueta(f))}</option>`).join("")}</select>`;
    else h += `<input name="${k}" type="${t}" value="${esc(edit && edit.entidad === e ? edit.datos[k] : k === "fecha" ? new Date().toLocaleDateString("sv") : "")}" ${t === "number" ? 'step="any" min="0"' : ""} ${req ? "required" : ""}>`;
    h += "</label>";
  }
  return h + `<p class="msg">${esc(msg)}</p><button>Guardar (queda en el dispositivo)</button></form>`;
}
async function tabla(e, agro) {
  const fs = await filas(e), N = await nombres(), cols = CAMPOS[e].map(c => c[0]), rev = {};
  if (!fs.length) return `<div class="card">Sin registros de ${e}.</div>`;
  const conRev = agro && e !== "revision" && e !== "calculo", val = (f, c) => c.endsWith("_uuid") ? N[f[c]] || "" : f[c];
  if (conRev) for (const r of await filas("revision")) rev[r.registro_uuid] = rev[r.registro_uuid] || r;
  return `<div class="card tabla"><p>${e === "insumo" ? '<button data-exp="insumo">Exportar inventario de bodega (Excel)</button>' : ""}<input class="bus" placeholder="Buscar..."></p><table><tr>` +
    cols.map(c => `<th>${rot(c)}</th>`).join("") + `<th>Estado</th>${conRev ? "<th>Revisión</th>" : ""}<th></th></tr>` +
    fs.map(f => { const r = rev[f.uuid]; return `<tr>${cols.map(c => `<td>${esc(val(f, c))}</td>`).join("")}<td>${chip(f)}</td>` +
      (conRev ? `<td>${r ? esc(r.resultado) + (r.observacion ? ": " + esc(r.observacion) : "") : "Sin revisar"} <button data-rev="${f.uuid}" data-r="Aprobada" title="Aprobar">✔</button><button data-rev="${f.uuid}" data-r="Observada" title="Observar">!</button></td>` : "") +
      `<td>${f.estado !== "sincronizado" ? (!agro || e === "parametro" ? `<button data-ed="${f.uuid}">Editar</button>` : "") + `<button data-del="${f.uuid}">Descartar</button>` : ""}</td></tr>`; }).join("") + "</table></div>";
}
const subtabs = (lista, ap) => `<div class="sub">${lista.map(x => `<button data-e="${x}" class="${x === ent[ap] ? "on" : ""}">${x === "insumo" ? "insumo (bodega)" : x}</button>`).join("")}</div>`;

async function vistaProductor() { return subtabs(PROD, "productor") + await formulario(ent.productor) + await tabla(ent.productor); }
async function vistaAgronomo() {
  const ps = await filas("parametro");
  const resumen = (await Promise.all(AGRO.map(async x => `${x}: <b>${(await filas(x)).length}</b>`))).join(" · ");
  return `<div class="card">Registros visibles: ${resumen}</div>` + subtabs(AGRO, "agronomo") + await tabla(ent.agronomo, true) +
    `<div class="card"><h3>Cálculo de dosis</h3><p class="msg">Los parámetros deben ser definidos y validados por el especialista agrícola.</p>
     <form id="d"><label>Parámetro<select name="p" required>${ps.map(p => `<option value="${p.uuid}">${esc(p.producto)} (${esc(p.dosis_por_ha)} ${esc(p.unidad)}/ha)${p.validado_por ? "" : " - sin validar"}</option>`).join("")}</select></label>
     <label>Superficie (ha)<input name="s" type="number" step="any" min="0.0001" required></label><button>Calcular</button></form>
     <div class="res">${calc}</div></div>` + await formulario("parametro") + await tabla("parametro", true) + "<h3>Cálculos guardados</h3>" + await tabla("calculo", true);
}

const loginHTML = `<form id="l" class="login"><h3>Identificación</h3><label>Nombre<input name="n" required></label><label>Rol<select name="r"><option value="productor">Productor</option><option value="agronomo">Agrónomo</option></select></label><button>Ingresar</button><p class="msg">Identificación local de este MVP; no es autenticación con contraseña.</p></form>`;
async function render(force) {
  const n = (await all("registros")).filter(r => r.estado !== "sincronizado").length;
  $("#red").textContent = enLinea ? "En línea" : "Sin conexión"; $("#red").className = "chip " + (enLinea ? "on-l" : "off-l");
  $("#pend").textContent = n + " pendiente" + (n === 1 ? "" : "s");
  document.querySelectorAll("nav button").forEach(b => { b.classList.toggle("on", b.dataset.tab === tab); b.hidden = !ses || b.dataset.tab !== ses.rol; });
  $("#btnSalir").hidden = !ses; if (ses) $("#btnSalir").textContent = "Salir (" + ses.nombre + ")";
  if (!force && document.activeElement && document.activeElement.matches("input,select")) return; // no borrar un formulario en edición
  $("#vista").innerHTML = !ses ? loginHTML : tab === "productor" ? await vistaProductor() : await vistaAgronomo();
}

async function revisar(uuid, res) {
  let obs = ""; if (res === "Observada") { obs = prompt("Observación del agrónomo:"); if (obs === null) return; }
  await guardar("revision", { registro_uuid: uuid, resultado: res, observacion: obs.trim(), agronomo: ses.nombre });
}
// ---------- Exportación ----------
function descargar(blob, nombre) { const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = nombre; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); }
async function exportar(e) {
  const fecha = new Date().toISOString().slice(0, 10), base = "AraucaniaAGR_" + (e === "insumo" ? "inventario" : e) + "_" + fecha;
  await sincronizar();  // envía primero lo pendiente para que el .xlsx incluya todo
  if (enLinea) { try { const r = await fetch(`/api/exportar/${e}.xlsx`); if (r.ok) return descargar(await r.blob(), base + ".xlsx"); } catch { /* cae a CSV */ } }
  // Sin conexión: CSV generado en el dispositivo (UTF-8 con BOM, separador ";" para Excel en español), incluye registros pendientes
  const cols = CAMPOS[e].map(c => c[0]).filter(c => !c.endsWith("_uuid")), fs = await filas(e);
  let l;
  if (e === "insumo") {
    const uso = {}; for (const x of await filas("labor")) if (x.insumo_uuid) uso[x.insumo_uuid] = (uso[x.insumo_uuid] || 0) + (Number(x.cantidad_insumo) || 0);
    l = [["Insumo", "Tipo", "Unidad", "Stock registrado", "Usado en labores", "Estado"], ...fs.map(f => [f.nombre, f.tipo ?? "", f.unidad, f.stock ?? "", uso[f.uuid] || 0, f.estado])];
  } else l = [[...cols.map(rot), "estado"], ...fs.map(f => [...cols.map(c => f[c] ?? ""), f.estado])];
  descargar(new Blob(["\ufeff" + l.map(r => r.map(v => '"' + String(v).replace(/"/g, '""') + '"').join(";")).join("\r\n")], { type: "text/csv" }), base + ".csv");
}

// ---------- Eventos ----------
document.addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.exp) return exportar(b.dataset.exp);
  if (b.dataset.del) { if (confirm("¿Descartar este registro que aún no se sincroniza?")) tx("registros", "readwrite", o => o.delete(b.dataset.del)).then(() => render(true)); return; }
  if (b.dataset.ed) { get("registros", b.dataset.ed).then(r => { edit = r; ent[tab] = r.entidad; render(true); }); return; }
  if (b.dataset.rev) return revisar(b.dataset.rev, b.dataset.r);
  if (b.dataset.sc && calcR) return guardar("calculo", { producto: calcR.producto, dosis_por_ha: calcR.dosis_por_ha, superficie_ha: calcR.superficie_ha, total: calcR.total, unidad: calcR.unidad });
  if (b.dataset.tab) { tab = b.dataset.tab; msg = ""; edit = null; render(true); }
  else if (b.dataset.e) { ent[tab] = b.dataset.e; msg = ""; edit = null; render(true); }
});
$("#btnSync").onclick = sincronizar;
$("#btnSalir").onclick = () => { localStorage.removeItem("agr_ses"); ses = null; render(true); };
document.addEventListener("input", e => { if (!e.target.classList.contains("bus")) return; const t = e.target.value.toLowerCase();
  e.target.closest(".card").querySelectorAll("tr").forEach((r, i) => { if (i) r.hidden = !r.textContent.toLowerCase().includes(t); }); });
document.addEventListener("submit", async e => {
  e.preventDefault(); const f = e.target, d = Object.fromEntries(new FormData(f));
  if (f.id === "f") {
    const datos = {}; for (const [k, t] of CAMPOS[f.dataset.e]) { const v = (d[k] || "").trim(); if (v !== "") datos[k] = t === "number" ? parseFloat(v) : v; }
    msg = "";
    if (edit && edit.entidad === f.dataset.e) { await put("registros", { ...edit, datos, estado: "pendiente", detalle: "" }); edit = null; await render(true); sincronizar(); }
    else await guardar(f.dataset.e, datos);
  } else if (f.id === "l") {
    ses = { nombre: d.n.trim(), rol: d.r }; localStorage.setItem("agr_ses", JSON.stringify(ses)); tab = ses.rol; await render(true);
  } else if (f.id === "d") {
    const p = (await filas("parametro")).find(x => x.uuid === d.p), sup = parseFloat(d.s); let r;
    try { r = await (await fetch("/api/dosis", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ parametro_uuid: d.p, superficie_ha: sup }), signal: AbortSignal.timeout(4000) })).json(); }
    catch { r = p ? { dosis_por_ha: p.dosis_por_ha, superficie_ha: sup, total: Number((p.dosis_por_ha * sup).toFixed(4)), unidad: p.unidad, producto: p.producto, validado: !!p.validado_por, local: true } : null; }
    calcR = r; calc = r && r.total !== undefined ? `Total: <b>${r.total} ${esc(r.unidad)}</b> de ${esc(r.producto)} <span class="chip ${r.validado ? "sincronizado" : "pendiente"}">${r.validado ? "Parámetro validado" : "Pendiente de validación"}</span> <small>(${r.local ? "cálculo local sin conexión" : "cálculo del servidor"})</small> <button data-sc="1">Guardar cálculo</button>` : "No se pudo calcular.";
    await render(true);
  }
});
window.addEventListener("online", sincronizar); window.addEventListener("offline", () => { enLinea = false; render(); });
setInterval(sincronizar, 15000);
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");
if (navigator.storage && navigator.storage.persist) navigator.storage.persist();  // evita que el navegador borre los registros locales
if (ses) tab = ses.rol;
render(true).then(sincronizar);
