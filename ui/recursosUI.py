from pathlib import Path
from PySide6.QtGui import QFontDatabase, QPixmap

UI_DIR = Path(__file__).resolve().parent
# La idea es que este modulo cargue los recursos que necesita la interfaz (el CSS y la fuente del logo) para sacarlo del main mas que nada
def cargar_fuentes():
    fuentes = UI_DIR / "Fuentes"

    for archivo in fuentes.glob("*.ttf"):
        font_id = QFontDatabase.addApplicationFont(str(archivo))

        if font_id == -1:
            print(f"No se pudo cargar la fuente: {archivo.name}")

def cargar_estilos():
    css_path = UI_DIR / "checss.css"
    return css_path.read_text(encoding="utf-8")

def corregirRuta(widget,ruta):
    ruta_completa = UI_DIR / ruta
    pixmap = QPixmap(str(ruta_completa))

    if pixmap.isNull():
        print(f"No se pudo cargar la imagen: {ruta_completa}")
        return

    widget.setPixmap(pixmap)