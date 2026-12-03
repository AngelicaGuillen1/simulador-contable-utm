"""Deja el aula de un estudiante en blanco, conservando su identidad y sus catálogos.

Borra el trabajo registrado (asientos, ventas, compras, movimientos e intentos) y guarda antes
una copia del aula. No toca la cuenta, la empresa, las cuentas, los terceros, los productos,
las actividades ni los casos: el aula queda como recién creada, con los valores propios del
estudiante.

    python database/reiniciar_aula.py --usuario jbarcia5085 --confirmar
    python database/reiniciar_aula.py --usuario jbarcia5085 --confirmar --restaurar-nombres

Sin `--confirmar` solo muestra qué borraría.
"""
import argparse
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime

# Tablas con trabajo del estudiante: se vacían.
BORRAR = [
    "detalle_asientos", "asientos", "asientos_historial",
    "detalle_ventas", "ventas", "detalle_compras", "compras",
    "movimientos_inventario", "kardex_lotes",
    "pagos", "cobros", "cuentas_cobrar", "cuentas_pagar",
    "movimientos_bancarios", "conciliaciones_bancarias", "movimientos_caja", "arqueos_caja",
    "transacciones_servicios", "documentos_fuente",
    "detalle_intentos", "intentos_estudiante", "eventos_estudiante",
    "evidencias", "evidencias_indice", "versiones_evidencia",
    "asignaciones_actividad", "sesiones_usuario", "auditoria",
]

# Tablas que dan identidad al aula: nunca se tocan.
CONSERVAR = [
    "empresas", "cuentas", "clientes", "proveedores", "productos", "bancos", "cajas",
    "actividades", "casos_simulacion", "simulaciones", "impuestos", "reglas_documento",
    "tipos_documento", "parametros", "periodos", "roles", "usuarios", "cursos",
    "matriculas", "catalogo_servicios", "aulas_estudiante",
]


def _existe(conexion, tabla):
    return conexion.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tabla,)).fetchone() is not None


def main():
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from config import Config

    analizador = argparse.ArgumentParser(description="Reinicia el aula de un estudiante")
    analizador.add_argument("--usuario", required=True, help="usuario del estudiante (sin @)")
    analizador.add_argument("--paralelo", default="B")
    analizador.add_argument("--confirmar", action="store_true", help="ejecuta el borrado")
    analizador.add_argument("--restaurar-nombres", action="store_true",
                            help="devuelve a las cuentas el nombre del catálogo original")
    argumentos = analizador.parse_args()

    ruta = os.path.join(Config.RUTA_AULAS, argumentos.paralelo, "%s.db" % argumentos.usuario)
    # Los respaldos quedan junto a la carpeta de aulas (/var/datos/respaldos en el servidor).
    respaldos = os.environ.get("RUTA_RESPALDOS") or os.path.join(
        os.path.dirname(Config.RUTA_AULAS), "respaldos")
    if not os.path.exists(ruta):
        print("   [ERROR] no existe el aula %s" % ruta)
        return 1

    conexion = sqlite3.connect(ruta)
    try:
        empresa = conexion.execute("SELECT razon_social, ruc FROM empresas LIMIT 1").fetchone()
        print("   aula    : %s" % ruta)
        print("   empresa : %s (%s)" % (empresa[0], empresa[1]) if empresa else "   empresa : —")

        antes = {}
        for tabla in BORRAR:
            if _existe(conexion, tabla):
                antes[tabla] = conexion.execute("SELECT COUNT(*) FROM %s" % tabla).fetchone()[0]
        con_trabajo = {t: n for t, n in antes.items() if n}

        print("   trabajo registrado por borrar:")
        if con_trabajo:
            for tabla, n in sorted(con_trabajo.items(), key=lambda x: -x[1]):
                print("      %-26s %d" % (tabla, n))
        else:
            print("      (el aula ya está en blanco)")

        if not argumentos.confirmar:
            print()
            print("   [SIMULACIÓN] no se borró nada. Repita con --confirmar para ejecutarlo.")
            return 0

        os.makedirs(respaldos, exist_ok=True)
        marca = datetime.now().strftime("%Y%m%d-%H%M%S")
        respaldo = os.path.join(respaldos, "aula-%s-%s.db" % (argumentos.usuario, marca))
        conexion.close()
        shutil.copy2(ruta, respaldo)
        print("   respaldo: %s" % respaldo)

        conexion = sqlite3.connect(ruta)
        conexion.execute("PRAGMA foreign_keys = OFF")
        borradas = 0
        for tabla in BORRAR:
            if _existe(conexion, tabla):
                conexion.execute("DELETE FROM %s" % tabla)
                borradas += 1
                if _existe(conexion, "sqlite_sequence"):
                    conexion.execute("DELETE FROM sqlite_sequence WHERE name = ?", (tabla,))
        if argumentos.restaurar_nombres:
            catalogo = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                    "database", "catalogo_cuentas.csv")
            if os.path.exists(catalogo):
                import csv
                with open(catalogo, encoding="utf-8-sig") as archivo:
                    for fila in csv.DictReader(archivo):
                        if fila.get("codigo") and fila.get("nombre"):
                            conexion.execute("UPDATE cuentas SET nombre = ? WHERE codigo = ?",
                                             (fila["nombre"].strip(), fila["codigo"].strip()))
        conexion.commit()
        conexion.execute("VACUUM")
        print("   tablas vaciadas: %d" % borradas)

        # VACUUM reescribe el archivo: si el reinicio corre como root, el aula quedaría de root y
        # el servicio (usuario `simulador`) respondería 500 al estudiante.
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            subprocess.run(["chown", "simulador:simulador", ruta], check=False)
            for sufijo in ("-wal", "-shm"):
                if os.path.exists(ruta + sufijo):
                    subprocess.run(["chown", "simulador:simulador", ruta + sufijo], check=False)

        pendientes = {t: conexion.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
                      for t in ("asientos", "detalle_asientos", "ventas", "compras")
                      if _existe(conexion, t)}
        print("   verificación: %s" % ", ".join("%s=%d" % (t, n) for t, n in pendientes.items()))
        conservado = [conexion.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
                      for t in ("cuentas", "productos", "clientes", "proveedores", "casos_simulacion")]
        print("   conservado: %d cuentas | %d productos | %d clientes | %d proveedores | %d casos"
              % tuple(conservado))
        return 0
    finally:
        try:
            conexion.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
