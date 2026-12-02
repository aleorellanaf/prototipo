"""AraucaníaAGR - Backend (Flask). Sirve la API y el frontend (PWA)."""
import io, os, sqlite3, uuid as uuidlib
from contextlib import contextmanager
from datetime import datetime, timezone
from flask import Flask, jsonify, request, send_file

BASE = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=os.path.join(BASE, "..", "frontend"), static_url_path="")

# Tipos: s=texto, f=número, d=fecha (AAAA-MM-DD). Las relaciones se guardan por UUID
# (generado en el dispositivo) para que el registro offline no dependa de IDs del servidor.
ENT = {
    "productor": {"nombre": "s", "rut": "s", "comuna": "s", "telefono": "s"},
    "predio": {"nombre": "s", "comuna": "s", "superficie_ha": "f", "productor_uuid": "s"},
    "cultivo": {"especie": "s", "predio_uuid": "s", "fecha_siembra": "d"},
    "insumo": {"nombre": "s", "tipo": "s", "unidad": "s", "stock": "f"},
    "labor": {"fecha": "d", "tipo": "s", "descripcion": "s", "predio_uuid": "s",
              "cultivo_uuid": "s", "insumo_uuid": "s", "cantidad_insumo": "f"},
    "revision": {"registro_uuid": "s", "resultado": "s", "observacion": "s", "agronomo": "s"},
    "calculo": {"producto": "s", "dosis_por_ha": "f", "superficie_ha": "f", "total": "f", "unidad": "s"},
    # Parámetros técnicos: los valores reales los define el especialista agrícola.
    "parametro": {"producto": "s", "cultivo": "s", "dosis_por_ha": "f", "unidad": "s", "validado_por": "s"},
}
REQ = {"productor": ["nombre"], "predio": ["nombre", "superficie_ha"], "cultivo": ["especie"],
       "insumo": ["nombre", "unidad"], "labor": ["fecha", "tipo"],
       "parametro": ["producto", "dosis_por_ha", "unidad"],
       "revision": ["registro_uuid", "resultado"], "calculo": ["producto", "total", "unidad"]}


def conectar():
    if os.getenv("SQLSERVER_CONN"):  # DRIVER={ODBC Driver 18 for SQL Server};SERVER=...;DATABASE=AraucaniaAGR;UID=..;PWD=..;TrustServerCertificate=yes
        import pyodbc
        return pyodbc.connect(os.environ["SQLSERVER_CONN"]), "mssql"
    ruta = os.getenv("AGR_SQLITE", os.path.join(BASE, "..", "data", "agr.db"))
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    return sqlite3.connect(ruta), "sqlite"


@contextmanager
def db():
    cx, d = conectar()
    try:
        yield cx, d
        cx.commit()
    finally:
        cx.close()


def q(cx, sql, args=()):
    cur = cx.cursor(); cur.execute(sql, args)
    if cur.description is None:
        return []
    n = [c[0] for c in cur.description]
    return [dict(zip(n, r)) for r in cur.fetchall()]


def ddl(t, cols, d):
    ty = {"s": "NVARCHAR(255)", "f": "FLOAT", "d": "NVARCHAR(10)"} if d == "mssql" else {"s": "TEXT", "f": "REAL", "d": "TEXT"}
    pk = "INT IDENTITY(1,1) PRIMARY KEY" if d == "mssql" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    body = f"id {pk}, uuid NVARCHAR(36) NOT NULL UNIQUE, creado_en NVARCHAR(40), sincronizado_en NVARCHAR(40), " + \
           ", ".join(f"{c} {ty[k]} NULL" for c, k in cols.items())
    return (f"IF OBJECT_ID(N'{t}','U') IS NULL CREATE TABLE {t} ({body})" if d == "mssql"
            else f"CREATE TABLE IF NOT EXISTS {t} ({body})")


def init_db():
    with db() as (cx, d):
        for t, c in ENT.items():
            cx.cursor().execute(ddl(t, c, d))


def ahora():
    return datetime.now(timezone.utc).isoformat()


def validar(ent, dat):
    for c in REQ[ent]:
        if dat.get(c) in (None, ""):
            return f"Campo obligatorio: {c}"
    for c, k in ENT[ent].items():
        v = dat.get(c)
        if v in (None, ""):
            continue
        if k == "f" and (isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0):
            return f"{c} debe ser un número no negativo"
        if k == "s" and not isinstance(v, str):
            return f"{c} debe ser texto"
        if k == "d":
            try: datetime.strptime(str(v), "%Y-%m-%d")
            except ValueError: return f"{c} debe tener formato AAAA-MM-DD"
    if ent == "predio" and dat["superficie_ha"] <= 0:
        return "superficie_ha debe ser mayor que 0"
    if ent == "parametro" and dat["dosis_por_ha"] <= 0:
        return "dosis_por_ha debe ser mayor que 0"
    if ent == "revision" and dat["resultado"] not in ("Aprobada", "Observada"):
        return "resultado debe ser Aprobada u Observada"
    return None


def calcular_dosis(dosis_por_ha, superficie_ha):
    """Escalamiento lineal: dosis por hectárea x superficie.
    PENDIENTE: la lógica completa (mezclas, rangos, tolerancias) debe ser confirmada por el especialista."""
    return round(dosis_por_ha * superficie_ha, 4)


@app.get("/")
def inicio():
    return app.send_static_file("index.html")


@app.get("/api/estado")
def estado():
    with db() as (cx, _):
        return jsonify({"ok": True, "totales": {t: q(cx, f"SELECT COUNT(*) AS n FROM {t}")[0]["n"] for t in ENT}})


@app.get("/api/registros/<ent>")
def listar(ent):
    if ent not in ENT:
        return jsonify({"error": "Entidad desconocida"}), 404
    with db() as (cx, _):
        return jsonify(q(cx, f"SELECT * FROM {ent} ORDER BY id DESC"))


@app.get("/api/exportar/<ent>.xlsx")
def exportar(ent):
    """Exporta una entidad (p. ej. insumo = inventario) a Excel (.xlsx)."""
    if ent not in ENT:
        return jsonify({"error": "Entidad desconocida"}), 404
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    if ent == "insumo":  # Inventario de bodega
        with db() as (cx, _):
            ins = q(cx, "SELECT * FROM insumo ORDER BY nombre")
            uso = {r["insumo_uuid"]: r["t"] for r in q(cx, "SELECT insumo_uuid, SUM(cantidad_insumo) AS t FROM labor WHERE insumo_uuid IS NOT NULL GROUP BY insumo_uuid")}
        wb = Workbook(); ws = wb.active; ws.title = "Inventario de bodega"
        ws.append(["Insumo", "Tipo", "Unidad", "Stock registrado", "Usado en labores", "Registrado (UTC)"])
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="195609")
        for i in ins:
            ws.append([i["nombre"], i["tipo"], i["unidad"], i["stock"], uso.get(i["uuid"], 0), i["creado_en"]])
        for col, w in zip("ABCDEF", (30, 18, 10, 18, 18, 28)):
            ws.column_dimensions[col].width = w
        ws.freeze_panes = "A2"; ws.auto_filter.ref = ws.dimensions
        ws.append([]); ws.append(["Fecha de emisión: " + datetime.now().strftime("%Y-%m-%d %H:%M")])
        ws.append(["Stock registrado: cantidad ingresada al crear el insumo. 'Usado en labores' suma lo registrado en las labores; el sistema no descuenta el stock automáticamente."])
        buf = io.BytesIO(); wb.save(buf); buf.seek(0)
        return send_file(buf, as_attachment=True, download_name=f"AraucaniaAGR_inventario_bodega_{datetime.now().strftime('%Y-%m-%d')}.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    cols = list(ENT[ent])
    with db() as (cx, _):
        filas = q(cx, f"SELECT * FROM {ent} ORDER BY id")
        N = {r["uuid"]: (r.get("nombre") or r.get("especie") or r.get("tipo") or r.get("producto") or "")
             for t in ENT for r in q(cx, f"SELECT * FROM {t}")}  # nombres de registros vinculados
    wb = Workbook(); ws = wb.active; ws.title = "Inventario" if ent == "insumo" else ent.capitalize()
    ws.append([c.replace("_uuid", "").replace("_", " ").capitalize() for c in cols] + ["Registrado (UTC)"])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="195609")
    for f in filas:
        ws.append([N.get(f[c], "") if c.endswith("_uuid") else f[c] for c in cols] + [f["creado_en"]])
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(40, max(12, max(len(str(c.value or "")) for c in col) + 2))
    ws.freeze_panes = "A2"; ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO(); wb.save(buf); buf.seek(0)
    nombre = f"AraucaniaAGR_{'inventario' if ent == 'insumo' else ent}_{datetime.now().strftime('%Y-%m-%d')}.xlsx"
    return send_file(buf, as_attachment=True, download_name=nombre,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.post("/api/sync")
def sync():
    """Recibe la cola offline. Idempotente: un UUID ya existente se informa como 'duplicado' y no se vuelve a insertar."""
    lote = (request.get_json(silent=True) or {}).get("registros")
    if not isinstance(lote, list):
        return jsonify({"error": "Se esperaba {'registros': [...]}"}), 400
    res = []
    with db() as (cx, _):
        for r in lote:
            uid, ent, dat = str(r.get("uuid", "")), r.get("entidad"), r.get("datos") or {}
            try: uuidlib.UUID(uid)
            except ValueError: res.append({"uuid": uid, "estado": "error", "detalle": "UUID inválido"}); continue
            if ent not in ENT or not isinstance(dat, dict):
                res.append({"uuid": uid, "estado": "error", "detalle": "Entidad o datos inválidos"}); continue
            err = validar(ent, dat)
            if err:
                res.append({"uuid": uid, "estado": "error", "detalle": err}); continue
            if q(cx, f"SELECT 1 AS x FROM {ent} WHERE uuid=?", (uid,)):
                res.append({"uuid": uid, "estado": "duplicado"}); continue
            cols = list(ENT[ent])
            cx.cursor().execute(
                f"INSERT INTO {ent} (uuid,creado_en,sincronizado_en,{','.join(cols)}) VALUES ({','.join('?' * (3 + len(cols)))})",
                [uid, r.get("creado_en"), ahora()] + [dat.get(c) if dat.get(c) != "" else None for c in cols])
            res.append({"uuid": uid, "estado": "creado"})
    return jsonify({"resultados": res})


@app.post("/api/dosis")
def dosis():
    j = request.get_json(silent=True) or {}
    sup = j.get("superficie_ha")
    if isinstance(sup, bool) or not isinstance(sup, (int, float)) or sup <= 0:
        return jsonify({"error": "superficie_ha debe ser un número mayor que 0"}), 400
    with db() as (cx, _):
        f = q(cx, "SELECT * FROM parametro WHERE uuid=?", (j.get("parametro_uuid"),))
    if not f:
        return jsonify({"error": "Parámetro no encontrado"}), 404
    p = f[0]
    return jsonify({"producto": p["producto"], "unidad": p["unidad"], "dosis_por_ha": p["dosis_por_ha"],
                    "superficie_ha": sup, "total": calcular_dosis(p["dosis_por_ha"], sup),
                    "validado": bool(p["validado_por"])})


init_db()
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=os.getenv("FLASK_DEBUG") == "1")
