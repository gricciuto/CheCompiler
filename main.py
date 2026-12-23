
import sys
import subprocess
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QFileDialog
)

from ui.checompiler import Ui_MainWindow

from CheLexer import CheLexer
from CheParser import CheParser
from CheChecker import check_program, SemanticError
from CheGenCodIR import CodeGenerator
from CheGenCodHaxe import CheGenCodHaxe
import CheCompiladorLLVM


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

    def iniciar_voz(self):
        self.log("El reconocimiento de voz todavía no está implementado.")


# ==========================================
# INICIO DE LA APLICACION
# ==========================================

if __name__ == "__main__":

    app = QApplication(sys.argv)

    # Cargar CSS
    ruta_css = BASE_DIR / "ui" / "checss.css"

    try:
        with open(ruta_css, "r", encoding="utf-8") as archivo:
            app.setStyleSheet(archivo.read())

    except FileNotFoundError:
        print(f"No se encontró el archivo CSS: {ruta_css}")

    # Mostrar ventana
    ventana = MainWindow()
    ventana.show()

    sys.exit(app.exec())
