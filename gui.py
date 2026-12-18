import os
from PyQt6.QtCore import QThread, pyqtSignal, Qt
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QGroupBox,
    QPushButton, QLabel, QStackedWidget, QFileDialog, QSpinBox,
    QDoubleSpinBox, QLineEdit, QTextEdit, QProgressBar,
    QMessageBox, QCheckBox, QComboBox
)
import descargas
import limpieza


class DownloadWorker(QThread):
    log = pyqtSignal(str)
    progress = pyqtSignal(int, int)
    finished = pyqtSignal()

    def __init__(self, años, semestres, carpeta_salida, tipos_reporte, sectores):
        super().__init__()
        self.años = años
        self.semestres = semestres
        self.carpeta_salida = carpeta_salida
        self.tipos_reporte = tipos_reporte
        self.sectores = sectores

    def run(self):
        os.makedirs(self.carpeta_salida, exist_ok=True)
        total = (
            len(self.tipos_reporte)
            * len(self.sectores)
            * len(self.años)
            * len(self.semestres)
        )
        actual = 0

        for nombre_tipo, subdominio in self.tipos_reporte.items():
            for sector in self.sectores:
                for año in self.años:
                    for semestre in self.semestres:
                        actual += 1
                        url = f"https://{subdominio}.mercadopublico.cl/sector/{año}/{semestre}/{sector}.7z"
                        destino = os.path.join(self.carpeta_salida, nombre_tipo, sector, f"{año}_{semestre}")
                        ruta_7z = os.path.join(self.carpeta_salida, f"{nombre_tipo}_{sector}_{año}_{semestre}.7z")

                        try:
                            ok = descargas.descargar_y_extraer(url, ruta_7z, destino)
                            estado = "OK / Existe" if ok else "SKIP (no disponible)"
                            self.log.emit(f"[{estado}] {nombre_tipo} | {sector} | {año} {semestre}")
                        except Exception as e:
                            self.log.emit(f"[ERROR] {url} -> {e}")

                        self.progress.emit(actual, total)

        self.finished.emit()


class CleanWorker(QThread):
    log = pyqtSignal(str)
    finished = pyqtSignal(bool)

    def __init__(self, config):
        super().__init__()
        self.config = config

    def run(self):
        try:
            limpieza.ejecutar_pipeline(**self.config, log_cb=self.log.emit)
            self.finished.emit(True)
        except Exception as e:
            self.log.emit(f"[ERROR] {e}")
            self.finished.emit(False)


class MainWindow(QWidget):
    def __init__(
        self,
        años_default,
        semestres,
        carpeta_salida,
        tipos_reporte,
        sectores,
        carpeta_procesados=limpieza.OUT_DIR,
    ):
        super().__init__()
        self.setWindowTitle("Mercado Público - Panel de Control")
        self.resize(600, 560)

        self.años_default = años_default
        self.semestres = semestres
        self.carpeta_salida = carpeta_salida
        self.carpeta_procesados = carpeta_procesados
        self.tipos_reporte = tipos_reporte
        self.sectores = sectores
        self.worker = None
        self._reemplazo_confirmado_dir = None

        self.stack = QStackedWidget()
        self.menu_page = self._crear_menu_principal()
        self.descargas_page = self._crear_vista_descargas()
        self.limpieza_page = self._crear_vista_limpieza()

        self.stack.addWidget(self.menu_page)
        self.stack.addWidget(self.descargas_page)
        self.stack.addWidget(self.limpieza_page)

        layout = QVBoxLayout(self)
        layout.addWidget(self.stack)

        self.actualizar_estado_menu()

    def _crear_menu_principal(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(12)

        titulo = QLabel("Menú Principal")
        titulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        titulo.setStyleSheet("font-size: 18px; font-weight: bold; margin-bottom: 10px;")
        layout.addWidget(titulo)

        self.btn_simular = QPushButton("Simular datos")
        self.btn_ajustes = QPushButton("Ajustes de simulación")
        self.btn_descargar_menu = QPushButton("Descargar datos")
        self.btn_limpiar_menu = QPushButton("Limpiar datos")
        self.btn_salir = QPushButton("Salir")

        for btn in (
            self.btn_simular,
            self.btn_ajustes,
            self.btn_descargar_menu,
            self.btn_limpiar_menu,
            self.btn_salir,
        ):
            btn.setMinimumHeight(38)
            btn.setMinimumWidth(240)
            layout.addWidget(btn)

        self.btn_simular.clicked.connect(lambda: None)
        self.btn_ajustes.clicked.connect(
            lambda: QMessageBox.information(self, "Ajustes", "Ajustes de simulación pendientes.")
        )
        self.btn_descargar_menu.clicked.connect(lambda: self.stack.setCurrentWidget(self.descargas_page))
        self.btn_limpiar_menu.clicked.connect(self._abrir_limpieza)
        self.btn_salir.clicked.connect(self.close)

        return page

    def _crear_vista_descargas(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        fila_fechas = QHBoxLayout()
        fila_fechas.addWidget(QLabel("Año inicio:"))
        self.spin_inicio = QSpinBox()
        self.spin_inicio.setRange(2010, 2030)
        self.spin_inicio.setValue(min(self.años_default))
        fila_fechas.addWidget(self.spin_inicio)

        fila_fechas.addWidget(QLabel("Año fin:"))
        self.spin_fin = QSpinBox()
        self.spin_fin.setRange(2010, 2030)
        self.spin_fin.setValue(max(self.años_default))
        fila_fechas.addWidget(self.spin_fin)
        layout.addLayout(fila_fechas)

        fila_dir = QHBoxLayout()
        self.input_dir = QLineEdit(self.carpeta_salida)
        self.input_dir.setReadOnly(True)
        btn_examinar = QPushButton("Examinar...")
        btn_examinar.clicked.connect(self._seleccionar_directorio_raw)
        fila_dir.addWidget(QLabel("Directorio:"))
        fila_dir.addWidget(self.input_dir)
        fila_dir.addWidget(btn_examinar)
        layout.addLayout(fila_dir)

        self.progress_bar = QProgressBar()
        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.log_box)

        fila_acciones = QHBoxLayout()
        self.btn_volver_desc = QPushButton("← Volver al menú")
        self.btn_iniciar_descarga = QPushButton("Descargar")
        self.btn_volver_desc.clicked.connect(self._volver_al_menu)
        self.btn_iniciar_descarga.clicked.connect(self._iniciar_descarga)
        fila_acciones.addWidget(self.btn_volver_desc)
        fila_acciones.addWidget(self.btn_iniciar_descarga)
        layout.addLayout(fila_acciones)

        return page

    def _crear_vista_limpieza(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        # Directorios y formato
        grupo_rutas = QGroupBox("Rutas y salida")
        form_rutas = QFormLayout(grupo_rutas)

        fila_raw = QHBoxLayout()
        self.input_raw_limp = QLineEdit(self.carpeta_salida)
        self.input_raw_limp.setReadOnly(True)
        btn_raw = QPushButton("Examinar...")
        btn_raw.clicked.connect(self._seleccionar_directorio_raw)
        fila_raw.addWidget(self.input_raw_limp)
        fila_raw.addWidget(btn_raw)
        form_rutas.addRow("Datos crudos:", fila_raw)

        fila_out = QHBoxLayout()
        self.input_out_limp = QLineEdit(self.carpeta_procesados)
        self.input_out_limp.setReadOnly(True)
        btn_out = QPushButton("Examinar...")
        btn_out.clicked.connect(self._seleccionar_directorio_out)
        fila_out.addWidget(self.input_out_limp)
        fila_out.addWidget(btn_out)
        form_rutas.addRow("Datos procesados:", fila_out)

        self.combo_formato = QComboBox()
        self.combo_formato.addItems(["parquet", "csv", "ambos"])
        form_rutas.addRow("Formato:", self.combo_formato)
        layout.addWidget(grupo_rutas)

        # Opciones estadísticas
        grupo_stats = QGroupBox("Filtros y variables para el análisis")
        form_stats = QFormLayout(grupo_stats)

        self.chk_adjudicadas = QCheckBox("Solo licitaciones adjudicadas")
        self.chk_adjudicadas.setChecked(True)
        form_stats.addRow(self.chk_adjudicadas)

        self.chk_log = QCheckBox("Calcular log(duración) como variable respuesta")
        self.chk_log.setChecked(True)
        form_stats.addRow(self.chk_log)

        self.chk_expost = QCheckBox("Excluir variables ex-post (ExtensionPlazo) para evitar leakage")
        self.chk_expost.setChecked(True)
        form_stats.addRow(self.chk_expost)

        fila_outliers = QHBoxLayout()
        self.chk_max_dias = QCheckBox("Limitar duración máxima (días):")
        self.spin_max_dias = QSpinBox()
        self.spin_max_dias.setRange(7, 3650)
        self.spin_max_dias.setValue(365)
        self.spin_max_dias.setEnabled(False)
        self.chk_max_dias.toggled.connect(self.spin_max_dias.setEnabled)
        fila_outliers.addWidget(self.chk_max_dias)
        fila_outliers.addWidget(self.spin_max_dias)
        form_stats.addRow(fila_outliers)

        fila_oc = QHBoxLayout()
        self.chk_oc = QCheckBox("Features históricas de Órdenes de Compra (umbral P):")
        self.chk_oc.setChecked(True)
        self.spin_percentil_oc = QSpinBox()
        self.spin_percentil_oc.setRange(50, 95)
        self.spin_percentil_oc.setValue(75)
        self.chk_oc.toggled.connect(self.spin_percentil_oc.setEnabled)
        fila_oc.addWidget(self.chk_oc)
        fila_oc.addWidget(self.spin_percentil_oc)
        form_stats.addRow(fila_oc)

        fila_var = QHBoxLayout()
        self.chk_descartar_var = QCheckBox("Descartar dicotómicas con clase minoritaria <")
        self.spin_umbral_var = QDoubleSpinBox()
        self.spin_umbral_var.setRange(0.005, 0.20)
        self.spin_umbral_var.setSingleStep(0.005)
        self.spin_umbral_var.setDecimals(3)
        self.spin_umbral_var.setValue(0.02)
        self.spin_umbral_var.setEnabled(False)
        self.chk_descartar_var.toggled.connect(self.spin_umbral_var.setEnabled)
        fila_var.addWidget(self.chk_descartar_var)
        fila_var.addWidget(self.spin_umbral_var)
        form_stats.addRow(fila_var)

        layout.addWidget(grupo_stats)

        # Ollama opcional
        grupo_llm = QGroupBox("Clasificación de texto libre (Ollama, opcional)")
        form_llm = QFormLayout(grupo_llm)

        self.chk_ollama = QCheckBox("Clasificar con LLM local (usa caché incremental)")
        form_llm.addRow(self.chk_ollama)

        self.input_ollama_model = QLineEdit(limpieza.OLLAMA_MODEL)
        self.input_ollama_model.setEnabled(False)
        form_llm.addRow("Modelo:", self.input_ollama_model)

        self.spin_ollama_max = QSpinBox()
        self.spin_ollama_max.setRange(0, 100000)
        self.spin_ollama_max.setSpecialValueText("Todas")
        self.spin_ollama_max.setEnabled(False)
        form_llm.addRow("Límite filas nuevas:", self.spin_ollama_max)

        self.chk_ollama.toggled.connect(self.input_ollama_model.setEnabled)
        self.chk_ollama.toggled.connect(self.spin_ollama_max.setEnabled)
        layout.addWidget(grupo_llm)

        # Estado y log
        self.lbl_estado_limp = QLabel()
        self.progress_limp = QProgressBar()
        self.progress_limp.setRange(0, 1)
        self.log_limp = QTextEdit()
        self.log_limp.setReadOnly(True)
        layout.addWidget(self.lbl_estado_limp)
        layout.addWidget(self.progress_limp)
        layout.addWidget(self.log_limp)

        # Botones
        fila_acciones = QHBoxLayout()
        self.btn_volver_limp = QPushButton("← Volver al menú")
        self.btn_ejecutar_limp = QPushButton("Ejecutar limpieza")
        self.btn_volver_limp.clicked.connect(self._volver_al_menu)
        self.btn_ejecutar_limp.clicked.connect(self._iniciar_limpieza)
        fila_acciones.addWidget(self.btn_volver_limp)
        fila_acciones.addWidget(self.btn_ejecutar_limp)
        layout.addLayout(fila_acciones)

        return page

    def _seleccionar_directorio_raw(self):
        carpeta = QFileDialog.getExistingDirectory(self, "Seleccionar directorio de datos crudos", self.carpeta_salida)
        if carpeta:
            self.carpeta_salida = carpeta
            self.input_dir.setText(carpeta)
            self.input_raw_limp.setText(carpeta)
            self.actualizar_estado_menu()

    def _seleccionar_directorio_out(self):
        carpeta = QFileDialog.getExistingDirectory(self, "Seleccionar directorio de salida", self.carpeta_procesados)
        if carpeta:
            self.carpeta_procesados = carpeta
            self.input_out_limp.setText(carpeta)
            self._reemplazo_confirmado_dir = None
            self._actualizar_label_limpieza()
            self.actualizar_estado_menu()

    def _hay_archivos(self, carpeta):
        if not os.path.isdir(carpeta):
            return False
        return any(files for _, _, files in os.walk(carpeta))

    def _archivos_procesados(self, carpeta=None):
        ruta = carpeta or self.carpeta_procesados
        candidatos = [
            f"{limpieza.ARCHIVO_SALIDA}.parquet",
            f"{limpieza.ARCHIVO_SALIDA}.csv",
        ]
        return [nombre for nombre in candidatos if os.path.isfile(os.path.join(ruta, nombre))]

    def _actualizar_label_limpieza(self):
        existentes = self._archivos_procesados()
        if existentes:
            self.lbl_estado_limp.setText(f"Datos procesados existentes: {', '.join(existentes)} (se reemplazarán al ejecutar)")
            self.lbl_estado_limp.setStyleSheet("color: #2e7d32; font-weight: bold;")
        else:
            self.lbl_estado_limp.setText("Sin datos procesados en el directorio de salida.")
            self.lbl_estado_limp.setStyleSheet("")

    def _marcar_boton(self, boton, texto_base, listo):
        if listo:
            boton.setText(f"{texto_base}  ✓")
            boton.setStyleSheet("color: #2e7d32; font-weight: bold;")
        else:
            boton.setText(texto_base)
            boton.setStyleSheet("")

    def actualizar_estado_menu(self):
        self._marcar_boton(self.btn_descargar_menu, "Descargar datos", self._hay_archivos(self.carpeta_salida))
        self._marcar_boton(self.btn_limpiar_menu, "Limpiar datos", bool(self._archivos_procesados()))

    def _confirmar_reemplazo(self):
        existentes = self._archivos_procesados()
        if not existentes:
            return True
        resp = QMessageBox.question(
            self,
            "Datos procesados existentes",
            f"Ya existen datos procesados en:\n{self.carpeta_procesados}\n({', '.join(existentes)})\n\n"
            "¿Deseas reemplazarlos con nuevas configuraciones de limpieza?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return resp == QMessageBox.StandardButton.Yes

    def _abrir_limpieza(self):
        if self._archivos_procesados():
            if not self._confirmar_reemplazo():
                return
            self._reemplazo_confirmado_dir = os.path.abspath(self.carpeta_procesados)
        else:
            self._reemplazo_confirmado_dir = None

        self._actualizar_label_limpieza()
        self.stack.setCurrentWidget(self.limpieza_page)

    def _volver_al_menu(self):
        self.actualizar_estado_menu()
        self.stack.setCurrentWidget(self.menu_page)

    def _iniciar_descarga(self):
        inicio = self.spin_inicio.value()
        fin = self.spin_fin.value()
        if inicio > fin:
            QMessageBox.warning(self, "Fechas inválidas", "El año de inicio no puede ser mayor al de fin.")
            return

        años = list(range(inicio, fin + 1))
        self.log_box.clear()
        self.progress_bar.setValue(0)
        self.btn_iniciar_descarga.setEnabled(False)
        self.btn_volver_desc.setEnabled(False)

        self.worker = DownloadWorker(
            años, self.semestres, self.carpeta_salida, self.tipos_reporte, self.sectores
        )
        self.worker.log.connect(self.log_box.append)
        self.worker.progress.connect(self._actualizar_progreso)
        self.worker.finished.connect(self._descarga_finalizada)
        self.worker.start()

    def _actualizar_progreso(self, actual, total):
        self.progress_bar.setMaximum(total)
        self.progress_bar.setValue(actual)

    def _descarga_finalizada(self):
        self.btn_iniciar_descarga.setEnabled(True)
        self.btn_volver_desc.setEnabled(True)
        self.actualizar_estado_menu()
        self.log_box.append("Proceso finalizado.")

    def _iniciar_limpieza(self):
        if not self._hay_archivos(self.carpeta_salida):
            QMessageBox.warning(self, "Sin datos crudos", f"No hay archivos en:\n{self.carpeta_salida}")
            return

        dir_actual = os.path.abspath(self.carpeta_procesados)
        if self._archivos_procesados() and dir_actual != self._reemplazo_confirmado_dir:
            if not self._confirmar_reemplazo():
                return

        config = {
            "raw_dir": self.carpeta_salida,
            "out_dir": self.carpeta_procesados,
            "solo_adjudicadas": self.chk_adjudicadas.isChecked(),
            "calcular_log": self.chk_log.isChecked(),
            "max_dias": self.spin_max_dias.value() if self.chk_max_dias.isChecked() else None,
            "excluir_expost": self.chk_expost.isChecked(),
            "incluir_oc": self.chk_oc.isChecked(),
            "percentil_oc": self.spin_percentil_oc.value(),
            "descartar_baja_varianza": self.chk_descartar_var.isChecked(),
            "umbral_varianza": self.spin_umbral_var.value(),
            "usar_ollama": self.chk_ollama.isChecked(),
            "ollama_model": self.input_ollama_model.text().strip() or limpieza.OLLAMA_MODEL,
            "ollama_max": self.spin_ollama_max.value() or None,
            "formato_salida": self.combo_formato.currentText(),
        }

        self.log_limp.clear()
        self.progress_limp.setRange(0, 0)
        self.btn_ejecutar_limp.setEnabled(False)
        self.btn_volver_limp.setEnabled(False)

        self.worker = CleanWorker(config)
        self.worker.log.connect(self.log_limp.append)
        self.worker.finished.connect(self._limpieza_finalizada)
        self.worker.start()

    def _limpieza_finalizada(self, ok):
        self.progress_limp.setRange(0, 1)
        self.progress_limp.setValue(1 if ok else 0)
        self.btn_ejecutar_limp.setEnabled(True)
        self.btn_volver_limp.setEnabled(True)
        self._reemplazo_confirmado_dir = None
        self._actualizar_label_limpieza()
        self.actualizar_estado_menu()
        self.log_limp.append("Limpieza finalizada." if ok else "La limpieza terminó con errores.")