import json, os, sys, tempfile, unittest, uuid
os.environ["AGR_SQLITE"] = os.path.join(tempfile.mkdtemp(), "test.db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from app import app  # noqa: E402

c = app.test_client()
reg = lambda ent, **d: {"uuid": str(uuid.uuid4()), "entidad": ent, "datos": d, "creado_en": "2026-11-11T10:00:00Z"}
sync = lambda *r: c.post("/api/sync", json={"registros": list(r)}).get_json()["resultados"]
total = lambda ent: len(c.get(f"/api/registros/{ent}").get_json())


class Sync(unittest.TestCase):
    def test_registro_offline_llega_al_servidor(self):
        r = reg("predio", nombre="Potrero Norte", superficie_ha=3.5)
        self.assertEqual(sync(r)[0]["estado"], "creado")
        self.assertIn(r["uuid"], [x["uuid"] for x in c.get("/api/registros/predio").get_json()])

    def test_reenvio_no_duplica(self):
        r = reg("insumo", nombre="Insumo X", unidad="kg"); antes = total("insumo")
        self.assertEqual(sync(r)[0]["estado"], "creado")
        self.assertEqual(sync(r)[0]["estado"], "duplicado")
        self.assertEqual(total("insumo"), antes + 1)

    def test_error_en_un_registro_no_bloquea_el_lote(self):
        malo, bueno = reg("predio", nombre="Sin superficie"), reg("labor", fecha="2026-11-10", tipo="Siembra")
        self.assertEqual([x["estado"] for x in sync(malo, bueno)], ["error", "creado"])

    def test_validaciones(self):
        self.assertEqual(sync(reg("predio", nombre="A", superficie_ha=-1))[0]["estado"], "error")
        self.assertEqual(sync(reg("labor", fecha="10/11/2026", tipo="X"))[0]["estado"], "error")
        self.assertEqual(sync({"uuid": "no-uuid", "entidad": "predio", "datos": {}})[0]["estado"], "error")


class Exportar(unittest.TestCase):
    def test_inventario_xlsx(self):
        import io, openpyxl
        i = reg("insumo", nombre="Insumo Export", tipo="Fertilizante", unidad="kg", stock=25); sync(i)
        sync(reg("labor", fecha="2026-11-10", tipo="Aplicación", insumo_uuid=i["uuid"], cantidad_insumo=4))
        r = c.get("/api/exportar/insumo.xlsx")
        self.assertEqual(r.status_code, 200); self.assertIn("spreadsheetml", r.mimetype)
        filas = list(openpyxl.load_workbook(io.BytesIO(r.data)).active.values)
        self.assertEqual(filas[0][:5], ("Insumo", "Tipo", "Unidad", "Stock registrado", "Usado en labores"))
        self.assertIn(("Insumo Export", "Fertilizante", "kg", 25, 4), [f[:5] for f in filas[1:]])
        self.assertEqual(c.get("/api/exportar/xyz.xlsx").status_code, 404)


class Revision(unittest.TestCase):
    def test_revision_del_agronomo(self):
        l = reg("labor", fecha="2026-11-10", tipo="Riego"); sync(l)
        self.assertEqual(sync(reg("revision", registro_uuid=l["uuid"], resultado="Observada", observacion="Revisar volumen", agronomo="A"))[0]["estado"], "creado")
        self.assertEqual(sync(reg("revision", registro_uuid=l["uuid"], resultado="Otra"))[0]["estado"], "error")

    def test_export_resuelve_nombres_vinculados(self):
        import io, openpyxl
        p = reg("predio", nombre="Predio Vinculado", superficie_ha=1)
        sync(p, reg("labor", fecha="2026-11-10", tipo="Poda", predio_uuid=p["uuid"]))
        filas = list(openpyxl.load_workbook(io.BytesIO(c.get("/api/exportar/labor.xlsx").data)).active.values)
        self.assertTrue(any("Predio Vinculado" in f for f in filas[1:]))


class Dosis(unittest.TestCase):
    def test_casos_de_prueba(self):
        for k in json.load(open(os.path.join(os.path.dirname(__file__), "casos_dosis.json")))["casos"]:
            p = reg("parametro", producto="P", dosis_por_ha=k["dosis_por_ha"], unidad="u"); sync(p)
            r = c.post("/api/dosis", json={"parametro_uuid": p["uuid"], "superficie_ha": k["superficie_ha"]}).get_json()
            self.assertAlmostEqual(r["total"], k["esperado"], places=4); self.assertFalse(r["validado"])

    def test_parametro_validado_y_errores(self):
        p = reg("parametro", producto="P", dosis_por_ha=1, unidad="u", validado_por="Especialista"); sync(p)
        self.assertTrue(c.post("/api/dosis", json={"parametro_uuid": p["uuid"], "superficie_ha": 2}).get_json()["validado"])
        self.assertEqual(c.post("/api/dosis", json={"parametro_uuid": "x", "superficie_ha": 2}).status_code, 404)
        self.assertEqual(c.post("/api/dosis", json={"parametro_uuid": p["uuid"], "superficie_ha": 0}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
