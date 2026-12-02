"""Revisa, en solo lectura, el trabajo que un estudiante ha registrado en su aula.

Se usa desde el servidor (o desde la carpeta del proyecto) para saber si un aula tiene
movimientos antes de reiniciarla. Abre la base en modo `ro`: no puede escribir nada.

    python deploy/revisar_aula.py --usuario jbarcia5085
    python deploy/revisar_aula.py --usuario jbarcia5085 --detalle
"""
import argparse
import os
import sqlite3
import sys


def _abrir_solo_lectura(ruta):
    uri = "file:%s?mode=ro" % ruta.replace("\\", "/")
    conexion = sqlite3.connect(uri, uri=True)
    conexion.row_factory = sqlite3.Row
    return conexion


def _tabla(conexion, nombre):
    return conexion.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (nombre,)).fetchone()


def _contar(conexion, tabla):
    if not _tabla(conexion, tabla):
        return 0
    return conexion.execute("SELECT COUNT(*) FROM %s" % tabla).fetchone()[0]


def main():
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from config import Config

    analizador = argparse.ArgumentParser(description="Revisa un aula sin modificarla")
    analizador.add_argument("--usuario", required=True, help="usuario del estudiante (sin @)")
    analizador.add_argument("--paralelo", default="B")
    analizador.add_argument("--detalle", action="store_true", help="lista los asientos")
    argumentos = analizador.parse_args()

    ruta = os.path.join(Config.RUTA_AULAS, argumentos.paralelo, "%s.db" % argumentos.usuario)
    if not os.path.exists(ruta):
        print("   [ERROR] no existe el aula %s" % ruta)
        return 1

    conexion = _abrir_solo_lectura(ruta)
    try:
        empresa = conexion.execute("SELECT razon_social, ruc FROM empresas LIMIT 1").fetchone()
        print("   aula      : %s" % ruta)
        print("   empresa   : %s (%s)" % (empresa["razon_social"], empresa["ruc"]) if empresa else "   empresa   : —")

        total = _contar(conexion, "asientos")
        detalle = _contar(conexion, "detalle_asientos")
        estados = {f["estado"]: f["n"] for f in conexion.execute(
            "SELECT estado, COUNT(*) AS n FROM asientos GROUP BY estado")} if total else {}
        fechas = conexion.execute(
            "SELECT MIN(fecha) AS primera, MAX(fecha) AS ultima FROM asientos").fetchone() if total else None
        totales = conexion.execute(
            "SELECT COALESCE(SUM(debe),0) AS debe, COALESCE(SUM(haber),0) AS haber FROM detalle_asientos").fetchone()
        ventas = _contar(conexion, "ventas")
        compras = _contar(conexion, "compras")
        movimientos = _contar(conexion, "movimientos_inventario")
        historial = _contar(conexion, "asientos_historial")
        auditoria = _contar(conexion, "auditoria")
        auditoria_fechas = conexion.execute(
            "SELECT MIN(fecha_hora) AS primera, MAX(fecha_hora) AS ultima FROM auditoria").fetchone() \
            if _tabla(conexion, "auditoria") else None

        print("   asientos  : %d (%s)" % (total, ", ".join("%s: %d" % (k, v) for k, v in estados.items()) or "sin registros"))
        print("   líneas    : %d | debe %.2f | haber %.2f" % (detalle, totales["debe"], totales["haber"]))
        if fechas and fechas["primera"]:
            print("   fechas    : del %s al %s" % (fechas["primera"], fechas["ultima"]))
        print("   ventas    : %d | compras: %d | movimientos de inventario: %d" % (ventas, compras, movimientos))
        print("   corregidos: %d | auditoría: %d registros" % (historial, auditoria))
        if auditoria_fechas and auditoria_fechas["primera"]:
            print("   actividad : del %s al %s" % (auditoria_fechas["primera"], auditoria_fechas["ultima"]))

        if argumentos.detalle and total:
            print()
            print("   %-5s %-11s %-42s %10s" % ("N°", "fecha", "glosa", "total"))
            for fila in conexion.execute("""
                SELECT a.numero_asiento, a.fecha, a.glosa, a.estado,
                       (SELECT COALESCE(SUM(debe),0) FROM detalle_asientos d WHERE d.asiento_id = a.id) AS total
                FROM asientos a ORDER BY a.numero_asiento
            """):
                marca = "" if fila["estado"] == "CONTABILIZADO" else " [%s]" % fila["estado"]
                print("   %-5d %-11s %-42s %10.2f%s"
                      % (fila["numero_asiento"], fila["fecha"], (fila["glosa"] or "")[:42], fila["total"], marca))
        return 0
    finally:
        conexion.close()


if __name__ == "__main__":
    sys.exit(main())
