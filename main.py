
import sys
import subprocess
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QFileDialog
)

from ui.checompiler import Ui_MainWindow
from ui.recursosUI import cargar_estilos, cargar_fuentes, corregirRuta
import numpy as np
import sounddevice as sd
from PySide6.QtCore import QThread
from voz_whisper import TranscripcionWorker

from CheLexer import CheLexer
from CheParser import CheParser
from CheChecker import check_program, SemanticError
from CheGenCodIR import CodeGenerator
from CheGenCodHaxe import CheGenCodHaxe
import CheCompiladorLLVM
import ui.Recursos.Recursos


BASE_DIR = Path(__file__).resolve().parent


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()

        # Inicializar interfaz
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)
        # Limpiar estilos locales de Qt Designer
        self.setStyleSheet("")
        self.ui.frame.setStyleSheet("")

        # Instancias del compilador
        self.lexer = CheLexer()
        self.parser = CheParser()
        self.generador = CodeGenerator()
        self.generador_haxe = CheGenCodHaxe()

        # Ruta del ejecutable generado
        self.ruta_generada = None

        # Estado del módulo de voz (faster-whisper)
        self._grabando = False
        self._frames = []
        self._stream = None
        self._modelo_whisper = None
        self._hilo_voz = None
        self._worker_voz = None
        self._texto_btn_voz = self.ui.pushButton_5.text()
        self._tooltip_btn_voz = self.ui.pushButton_5.toolTip()

        # Conectar botones
        self.ui.compileButton.clicked.connect(self.compilar)
        self.ui.pushButton_2.clicked.connect(self.ejecutar)
        self.ui.pushButton_4.clicked.connect(self.buscar_ruta)
        self.ui.pushButton.clicked.connect(self.close)
        self.ui.pushButton_5.clicked.connect(self.iniciar_voz)

        # Ruta predeterminada
        self.ui.lineEdit.setText("salida/pru.exe")

        self.log("CheCompiler iniciado correctamente.")

    # ==========================================
    # CONSOLA
    # ==========================================

    def log(self, mensaje):
        self.ui.plainTextEdit_2.appendPlainText(str(mensaje))

    def limpiar_consola(self):
        self.ui.plainTextEdit_2.clear()

    # ==========================================
    # BUSCAR RUTA
    # ==========================================

    def buscar_ruta(self):
        ruta, _ = QFileDialog.getSaveFileName(
            self,
            "Seleccionar ruta de salida",
            str(BASE_DIR / "salida" / "pru.exe"),
            "Ejecutable (*.exe);;Haxe (*.hx);;Todos los archivos (*)"
        )

        if ruta:
            self.ui.lineEdit.setText(ruta)

    # ==========================================
    # COMPILACION
    # ==========================================

    def compilar(self):

        self.limpiar_consola()
        self.ruta_generada = None

        codigo = self.ui.plainTextEdit.toPlainText()

        if not codigo.strip():
            self.log("ERROR: El editor está vacío.")
            return

        try:
            self.log("Iniciando compilación...")
            self.log("Tokenizando código...")

            tokens = self.lexer.tokenize(codigo)

            self.log("Analizando sintaxis...")

            ast = self.parser.parse(tokens)

            self.log("Realizando análisis semántico...")

            tabla_simbolos = check_program(ast)

            self.log("Análisis semántico exitoso.")

            self.log(
                "Variables: " +
                str({k: v.tipo for k, v in tabla_simbolos.items()})
            )

            # Determinar lenguaje de salida
            lenguaje = self.ui.comboBox.currentText().strip().lower()

            ruta_texto = self.ui.lineEdit.text().strip()

            if not ruta_texto:
                ruta_texto = "salida/pru.exe"

            ruta = Path(ruta_texto)

            if not ruta.is_absolute():
                ruta = BASE_DIR / ruta

            ruta.parent.mkdir(parents=True, exist_ok=True)

            # ==================================
            # GENERAR HAXE
            # ==================================

            if "haxe" in lenguaje:

                ruta = ruta.with_suffix(".hx")

                self.generador_haxe.compilar(
                    ast,
                    str(ruta)
                )

                self.log("Código Haxe generado correctamente.")
                self.log(f"Archivo: {ruta}")

            # ==================================
            # GENERAR LLVM
            # ==================================

            else:

                ruta = ruta.with_suffix(".exe")

                self.log("Generando LLVM IR...")

                module = self.generador.generar_programa(ast)

                self.log("LLVM IR generado correctamente.")
                self.log("=" * 40)
                self.log(str(module))

                self.log("Compilando ejecutable...")

                CheCompiladorLLVM.compilar(
                    module,
                    str(ruta)
                )

                self.log("Ejecutable generado correctamente.")
                self.log(f"Archivo: {ruta}")

                self.ruta_generada = ruta

            self.ui.label_9.setText("Compilación exitosa")

        except SemanticError as e:

            self.log("ERROR SEMÁNTICO:")
            self.log(str(e))

            self.ui.label_9.setText("Error semántico")

        except Exception as e:

            self.log("ERROR DURANTE LA COMPILACIÓN:")
            self.log(f"{type(e).__name__}: {e}")

            self.ui.label_9.setText("Error de compilación")

    # ==========================================
    # EJECUTAR
    # ==========================================

    def ejecutar(self):

        if self.ruta_generada is None:
            self.log("ERROR: Primero tenés que compilar el programa.")
            return

        if not self.ruta_generada.exists():
            self.log("ERROR: No se encontró el ejecutable.")
            return

        try:
            self.log("Ejecutando programa...")

            subprocess.Popen(
                [str(self.ruta_generada)],
                cwd=str(self.ruta_generada.parent)
            )

            self.log("Programa iniciado correctamente.")

        except Exception as e:

            self.log("ERROR AL EJECUTAR:")
            self.log(str(e))

    # ==========================================
    # RECONOCIMIENTO DE VOZ
    # ==========================================

    #    def iniciar_voz(self):
    #   self.log("El reconocimiento de voz todavía no está implementado.")

# ==========================================
    # RECONOCIMIENTO DE VOZ (faster-whisper)
    # ==========================================

    def iniciar_voz(self):
        if self._hilo_voz is not None:
            return

        if not self._grabando:
            self._iniciar_grabacion()
        else:
            self._detener_y_transcribir()

    def _audio_callback(self, indata, frames, time_info, status):
        if self._grabando:
            self._frames.append(indata.copy())

    def _iniciar_grabacion(self):
        self._frames = []
        try:
            self._stream = sd.InputStream(
                samplerate=16000,
                channels=1,
                dtype="float32",
                callback=self._audio_callback,
            )
            self._grabando = True
            self._stream.start()

            if self._texto_btn_voz:
                self.ui.pushButton_5.setText("Detener")
            self.ui.pushButton_5.setToolTip("Detener grabación y transcribir")
            self.ui.label_9.setText("Escuchando...")
            self.log("Grabando... volvé a apretar el botón de voz para transcribir.")
        except Exception as e:
            self._grabando = False
            if self._stream is not None:
                try:
                    self._stream.close()
                except Exception:
                    pass
                self._stream = None
            self.ui.label_9.setText("Error de micrófono")
            self.log(f"ERROR DE MICRÓFONO: {e}")

    def _detener_y_transcribir(self):
        self._grabando = False

        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as e:
                self.log(f"Advertencia al cerrar micrófono: {e}")
            finally:
                self._stream = None

        if self._texto_btn_voz:
            self.ui.pushButton_5.setText(self._texto_btn_voz)
        self.ui.pushButton_5.setToolTip(self._tooltip_btn_voz)

        if not self._frames:
            self.ui.label_9.setText("Sin audio")
            self.log("No se capturó audio.")
            return

        audio = np.concatenate(self._frames, axis=0).flatten().astype(np.float32)
        self._frames = []

        if len(audio) < 4800:  # Menos de ~0,3 s a 16 kHz
            self.ui.label_9.setText("Audio muy corto")
            self.log("Audio demasiado corto, intentá de nuevo.")
            return

        self.ui.pushButton_5.setEnabled(False)
        if self._texto_btn_voz:
            self.ui.pushButton_5.setText("Procesando...")
        self.ui.label_9.setText("Procesando audio...")

        self._hilo_voz = QThread(self)
        self._worker_voz = TranscripcionWorker(
            audio=audio,
            modelo=self._modelo_whisper,
            tamanio_modelo="base",  # Probá "small" si querés más precisión
            usar_vad=True,          # Pasalo a False si recorta frases muy cortas
        )
        self._worker_voz.moveToThread(self._hilo_voz)

        self._hilo_voz.started.connect(self._worker_voz.ejecutar)
        self._worker_voz.estado.connect(self._on_estado_voz)
        self._worker_voz.modelo_listo.connect(self._guardar_modelo_voz)
        self._worker_voz.terminado.connect(self._on_voz_terminada)
        self._worker_voz.error.connect(self._on_error_voz)

        self._worker_voz.finalizado.connect(self._hilo_voz.quit)
        self._worker_voz.finalizado.connect(self._worker_voz.deleteLater)
        self._hilo_voz.finished.connect(self._hilo_voz.deleteLater)
        self._hilo_voz.finished.connect(self._limpiar_hilo_voz)

        self._hilo_voz.start()

    def _on_estado_voz(self, mensaje):
        self.ui.label_9.setText(mensaje)
        self.log(mensaje)

    def _guardar_modelo_voz(self, modelo):
        self._modelo_whisper = modelo

    def _on_voz_terminada(self, texto_crudo, texto_norm):
        if not texto_norm:
            self.ui.label_9.setText("Sin voz detectada")
            self.log("No se detectó voz clara.")
            return

        self.log(f"Oído: {texto_crudo}")
        self.log(f"Normalizado: {texto_norm}")
        self.ui.plainTextEdit.appendPlainText(texto_norm)
        self.ui.label_9.setText("Transcripción agregada")

    def _on_error_voz(self, mensaje):
        self.ui.label_9.setText("Error de transcripción")
        self.log(f"ERROR DE VOZ: {mensaje}")

    def _limpiar_hilo_voz(self):
        self._hilo_voz = None
        self._worker_voz = None
        self.ui.pushButton_5.setEnabled(True)
        if self._texto_btn_voz:
            self.ui.pushButton_5.setText(self._texto_btn_voz)
        self.ui.pushButton_5.setToolTip(self._tooltip_btn_voz)

    # ==========================================
    # CIERRE SEGURO
    # ==========================================

    def closeEvent(self, event):
        self._grabando = False

        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

        if self._hilo_voz is not None and self._hilo_voz.isRunning():
            self._hilo_voz.quit()
            self._hilo_voz.wait(3000)

        event.accept()

# ==========================================
# INICIO DE LA APLICACION
# ==========================================

if __name__ == "__main__":

    app = QApplication(sys.argv)

    cargar_fuentes()

    app.setStyleSheet(cargar_estilos())
    # Mostrar ventana
    ventana = MainWindow()

    ventana.show()

    sys.exit(app.exec())
