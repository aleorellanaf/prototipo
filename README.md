# AraucaníaAGR – MVP académico (AIEP)

PWA offline-first para pequeños agricultores de La Araucanía. Backend Flask (Python) + SQL Server; frontend HTML/JS con IndexedDB y Service Worker.

## Estructura
```
backend/app.py          API REST, validaciones, sincronización idempotente, cálculo de dosis
frontend/               index.html, app.js (IndexedDB + sync), sw.js (modo offline), style.css, manifest.json
tests/                  test_agr.py (unittest) + casos_dosis.json
database/               (reservado para scripts SQL Server definitivos)
data/                   base SQLite local de desarrollo (no se versiona)
```

## Ejecutar en VS Code
```bash
python -m venv .venv && .venv\Scripts\activate      # Windows (Linux/Mac: source .venv/bin/activate)
pip install flask
python backend/app.py                                 # http://localhost:8000
python -m unittest discover -s tests -v               # pruebas automáticas
```
Sin variables de entorno se usa SQLite (desarrollo). Para **SQL Server**:
```bash
pip install pyodbc          # requiere "ODBC Driver 18 for SQL Server" instalado
set SQLSERVER_CONN=DRIVER={ODBC Driver 18 for SQL Server};SERVER=localhost;DATABASE=AraucaniaAGR;UID=usuario;PWD=clave;TrustServerCertificate=yes
python backend/app.py       # crea las tablas si no existen (la base AraucaniaAGR debe existir)
```
> El camino SQL Server está implementado pero **no fue probado** en este entorno: debe verificarse en su máquina.

## Cómo funciona el modo sin conexión
Usuario → formulario → **IndexedDB** (estado `pendiente`, UUID generado en el dispositivo) → detección de red (consulta a `/api/estado`, cada 15 s y al evento `online`) → `POST /api/sync` → el servidor responde `creado` o `duplicado` por UUID → el registro pasa a `sincronizado`. Los errores de validación quedan visibles como `error` con su detalle.

## Prueba manual offline (evidencia para el informe)
1. Abrir `http://localhost:8000` con Chrome → DevTools → Application → verificar Service Worker activo.
2. Network → **Offline**. Crear 5 registros (predio, cultivo, insumo, labor). Deben mostrar *Pendiente de sincronizar* y el contador subir a 5.
3. Cerrar y reabrir la pestaña (sigue Offline): los 5 registros deben permanecer.
4. Network → **No throttling**. En ≤15 s (o con "Sincronizar") el contador debe volver a 0 y los registros pasar a *Sincronizado*.
5. Comparar con `GET /api/estado` o `/api/registros/predio`: el servidor debe tener exactamente 5 registros.
6. Repetir "Sincronizar": el total en el servidor no debe aumentar (sin duplicados).

## Pendientes (no definidos todavía)
- **Parámetros de dosificación reales** (cultivo, producto, unidad, tolerancia, lógica completa): los entrega/valida el especialista. Hoy `calcular_dosis` solo escala dosis por hectárea × superficie, y `casos_dosis.json` contiene valores de prueba aritméticos, no agronómicos.
- Autenticación y perfiles reales (hoy los módulos son pestañas sin clave).
- Service Worker en móviles requiere HTTPS (en `localhost` funciona sin él).
- API meteorológica: se considera fuera del MVP.

## Docker (Mac M1 y otros)
```bash
docker compose up --build        # app en http://localhost:8000, SQL Server en el puerto 1433
docker compose down              # detener (los datos persisten en el volumen sqldata)
docker compose down -v           # detener y borrar la base
```
Contraseña de `sa`: variable `SA_PASSWORD` (mínimo 8 caracteres con mayúscula, minúscula, número y símbolo).
En Mac M1: Docker Desktop → Settings → General → activar "Use Rosetta for x86_64/amd64 emulation", y asignar ≥ 4 GB de memoria (Resources).

## Exportar inventario a Excel
Botón **Exportar a Excel** sobre cada tabla (en *Insumo* se exporta el inventario). Con conexión descarga un `.xlsx` generado por el servidor (antes sincroniza los pendientes). Sin conexión descarga un `.csv` generado en el dispositivo, que Excel y Google Sheets abren, e incluye los registros pendientes. Si ya tenías el proyecto en Docker, ejecuta `docker compose up --build` para instalar `openpyxl`.

## Cambios de la versión 2
Service Worker con red primero (evita versiones antiguas), almacenamiento persistente, editar/descartar registros pendientes o con error, nombres vinculados visibles (trazabilidad), revisión del agrónomo (Aprobada/Observada con observación), cálculos de dosis guardables, identificación por rol, búsqueda en tablas y exportación con nombres vinculados.
Limitaciones declaradas: la identificación no usa contraseña; no se editan registros ya sincronizados; el stock no se descuenta (regla no definida).

## Inventario de bodega (Excel)
En la pestaña *insumo (bodega)* el botón **Exportar inventario de bodega** descarga un `.xlsx` con: insumo, tipo, unidad, stock registrado, usado en labores (suma de lo registrado) y fecha de registro. El stock no se descuenta automáticamente (regla no definida). Sin conexión descarga un `.csv` equivalente con los registros pendientes.
# prototipo
