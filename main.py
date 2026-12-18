import sys
from PyQt6.QtWidgets import QApplication
from gui import MainWindow


AÑOS = [2025, 2026] # Nuestra proporcion de datos a tratar... de preferencia
SEMESTRES = ["Sem1", "Sem2"]
CARPETA_SALIDA = "data/raw"

TIPOS_REPORTE = {
    "licitaciones": "chc-lic-files",
    "ordenes_compra": "chc-oc-files",
}

SECTORES = [
    "FuerzasArmadas",
    "Municipalidades",
    "Salud",
    "ObrasPublicas",
    "GobCentralUniversidades",
    "LegislativoJudicial",
    "Otros",
]

if __name__ == "__main__":
    app = QApplication(sys.argv)
    ventana = MainWindow(AÑOS, SEMESTRES, CARPETA_SALIDA, TIPOS_REPORTE, SECTORES)
    ventana.show()
    sys.exit(app.exec())

