"""Corrección de asientos contabilizados con historial de cambios.

El botón «Corregir» cambia las líneas del asiento (a diferencia de «Revertir», que deja el
original intacto) y guarda en `asientos_historial` la foto del antes y el después, con usuario,
fecha y motivo. Estas pruebas fijan ese comportamiento y sus restricciones.
"""
import sqlite3

import pytest

from services.accounting_service import AccountingService


def _cuentas(db):
    conexion = sqlite3.connect(db)
    try:
        return {fila[0]: fila[1] for fila in conexion.execute(
            "SELECT codigo, id FROM cuentas WHERE codigo IN ('1.1.01', '1.1.02', '3.1.01')")}
    finally:
        conexion.close()


def _asiento(db, monto=1000.0):
    ids = _cuentas(db)
    return AccountingService.create_journal_entry(
        1, "2026-10-02", "Aporte de los socios",
        [{"cuenta_id": ids["1.1.01"], "debe": monto, "haber": 0},
         {"cuenta_id": ids["3.1.01"], "debe": 0, "haber": monto}], db_path=db)


def _saldo(db, codigo):
    conexion = sqlite3.connect(db)
    try:
        return conexion.execute("""
            SELECT COALESCE(SUM(d.debe - d.haber), 0)
            FROM detalle_asientos d JOIN cuentas c ON c.id = d.cuenta_id
            WHERE c.codigo = ?
        """, (codigo,)).fetchone()[0]
    finally:
        conexion.close()


def _lineas(db, asiento_id):
    conexion = sqlite3.connect(db)
    try:
        return conexion.execute("""
            SELECT c.codigo, d.debe, d.haber
            FROM detalle_asientos d JOIN cuentas c ON c.id = d.cuenta_id
            WHERE d.asiento_id = ? ORDER BY d.id
        """, (asiento_id,)).fetchall()
    finally:
        conexion.close()


def test_la_correccion_cambia_las_lineas_y_el_saldo(db):
    saldo_inicial = _saldo(db, "1.1.01")
    asiento_id, _ = _asiento(db, 1000.0)
    ids = _cuentas(db)

    AccountingService.corregir_asiento(
        asiento_id, "2026-10-02", "Aporte de los socios (corregido)",
        [{"cuenta_id": ids["1.1.01"], "debe": 1000.0, "haber": 0},
         {"cuenta_id": ids["3.1.01"], "debe": 0, "haber": 1000.0}],
        motivo="Se corrigió la glosa", usuario_id=7, usuario="estudiante", db_path=db)

    assert _saldo(db, "1.1.01") == pytest.approx(saldo_inicial + 1000.0)
    assert AccountingService.get_journal_entry(asiento_id, db_path=db)["glosa"] == \
        "Aporte de los socios (corregido)"


def test_corregir_un_asiento_descuadrado_se_rechaza_sin_tocar_nada(db):
    asiento_id, _ = _asiento(db, 1000.0)
    ids = _cuentas(db)
    antes = _lineas(db, asiento_id)

    with pytest.raises(ValueError):
        AccountingService.corregir_asiento(
            asiento_id, "2026-10-02", "Mal corregido",
            [{"cuenta_id": ids["1.1.01"], "debe": 900.0, "haber": 0},
             {"cuenta_id": ids["3.1.01"], "debe": 0, "haber": 1000.0}], db_path=db)

    assert _lineas(db, asiento_id) == antes
    assert AccountingService.get_historial(asiento_id, db_path=db) == []


def test_no_se_puede_corregir_un_asiento_revertido(db):
    asiento_id, _ = _asiento(db, 500.0)
    AccountingService.reverse_journal_entry(asiento_id, db_path=db)
    ids = _cuentas(db)

    with pytest.raises(ValueError):
        AccountingService.corregir_asiento(
            asiento_id, "2026-10-02", "Intento",
            [{"cuenta_id": ids["1.1.01"], "debe": 500.0, "haber": 0},
             {"cuenta_id": ids["3.1.01"], "debe": 0, "haber": 500.0}], db_path=db)


def test_el_historial_guarda_antes_despues_motivo_usuario_y_fecha(db):
    asiento_id, _ = _asiento(db, 800.0)
    ids = _cuentas(db)

    momento = AccountingService.corregir_asiento(
        asiento_id, "2026-10-03", "Glosa nueva",
        [{"cuenta_id": ids["1.1.01"], "debe": 800.0, "haber": 0},
         {"cuenta_id": ids["3.1.01"], "debe": 0, "haber": 800.0}],
        motivo="Se cambió el banco por caja", usuario_id=9, usuario="julio", db_path=db)

    historial = AccountingService.get_historial(asiento_id, db_path=db)
    assert len(historial) == 1
    registro = historial[0]
    assert registro["usuario"] == "julio"
    assert registro["motivo"] == "Se cambió el banco por caja"
    assert registro["fecha_hora"] == momento
    assert registro["datos_anteriores"]["lineas"][0]["debe"] == pytest.approx(800.0)
    assert registro["datos_nuevos"]["glosa"] == "Glosa nueva"


def test_varias_correcciones_se_apilan_en_orden(db):
    saldo_inicial = _saldo(db, "1.1.01")
    asiento_id, _ = _asiento(db, 300.0)
    ids = _cuentas(db)
    for monto in (350.0, 400.0):
        AccountingService.corregir_asiento(
            asiento_id, "2026-10-02", "Glosa %s" % monto,
            [{"cuenta_id": ids["1.1.01"], "debe": monto, "haber": 0},
             {"cuenta_id": ids["3.1.01"], "debe": 0, "haber": monto}], db_path=db)

    historial = AccountingService.get_historial(asiento_id, db_path=db)
    assert [h["datos_nuevos"]["lineas"][0]["debe"] for h in historial] == [400.0, 350.0]
    assert _saldo(db, "1.1.01") == pytest.approx(saldo_inicial + 400.0)


def test_la_correccion_queda_en_la_auditoria(db):
    asiento_id, _ = _asiento(db, 250.0)
    ids = _cuentas(db)
    AccountingService.corregir_asiento(
        asiento_id, "2026-10-02", "Corregida",
        [{"cuenta_id": ids["1.1.01"], "debe": 250.0, "haber": 0},
         {"cuenta_id": ids["3.1.01"], "debe": 0, "haber": 250.0}],
        usuario_id=1, usuario="estudiante", db_path=db)

    conexion = sqlite3.connect(db)
    try:
        fila = conexion.execute(
            "SELECT accion FROM auditoria WHERE accion = 'CORREGIR_ASIENTO'").fetchone()
    finally:
        conexion.close()
    assert fila is not None


def test_las_paginas_de_correccion_e_historial_cargan(estudiante_client, db):
    asiento_id, _ = _asiento(db, 600.0)
    ids = _cuentas(db)
    AccountingService.corregir_asiento(
        asiento_id, "2026-10-02", "Corregida",
        [{"cuenta_id": ids["1.1.01"], "debe": 600.0, "haber": 0},
         {"cuenta_id": ids["3.1.01"], "debe": 0, "haber": 600.0}],
        motivo="Prueba de página", usuario_id=1, usuario="estudiante", db_path=db)

    correccion = estudiante_client.get("/contabilidad/diario/%d/corregir" % asiento_id)
    assert correccion.status_code == 200
    assert "Corregir asiento" in correccion.data.decode("utf-8")
    assert "Prueba de página" in correccion.data.decode("utf-8")

    historial = estudiante_client.get("/contabilidad/diario/%d/historial" % asiento_id)
    assert historial.status_code == 200
    assert "Historial del asiento" in historial.data.decode("utf-8")


def test_el_diario_muestra_los_botones_de_corregir_y_historial(estudiante_client, db):
    asiento_id, _ = _asiento(db, 120.0)
    ids = _cuentas(db)
    AccountingService.corregir_asiento(
        asiento_id, "2026-10-02", "Corregida",
        [{"cuenta_id": ids["1.1.01"], "debe": 120.0, "haber": 0},
         {"cuenta_id": ids["3.1.01"], "debe": 0, "haber": 120.0}], db_path=db)

    respuesta = estudiante_client.get("/contabilidad/diario")
    html = respuesta.data.decode("utf-8")
    assert respuesta.status_code == 200
    assert "Corregir" in html
    assert "Historial (1)" in html
