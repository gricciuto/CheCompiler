import re
import numpy as np
from PySide6.QtCore import QObject, Signal
from faster_whisper import WhisperModel

# ──────────────────────────────────────────────────────────────
# 1. PARSER DE NÚMEROS Y NORMALIZADOR (copiados de tu voz_main)
# ──────────────────────────────────────────────────────────────

UNIDADES = {
    "cero": 0, "uno": 1, "un": 1, "dos": 2, "tres": 3, "cuatro": 4,
    "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9,
}
ESPECIALES_11_15 = {
    "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
}
DIECI = {
    "dieciseis": 16, "dieciséis": 16, "diecisiete": 17,
    "dieciocho": 18, "diecinueve": 19,
}
VEINTI = {
    "veintiun": 21, "veintiuno": 21, "veintidos": 22, "veintidós": 22,
    "veintitres": 23, "veintitrés": 23, "veinticuatro": 24, "veinticinco": 25,
    "veintiseis": 26, "veintiséis": 26, "veintisiete": 27, "veintiocho": 28,
    "veintinueve": 29,
}
DECENAS = {
    "diez": 10, "veinte": 20, "treinta": 30, "cuarenta": 40, "cincuenta": 50,
    "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90,
}
CENTENAS = {
    "cien": 100, "ciento": 100, "doscientos": 200, "trescientos": 300,
    "cuatrocientos": 400, "quinientos": 500, "seiscientos": 600,
    "setecientos": 700, "ochocientos": 800, "novecientos": 900,
}
MULTIPLICADORES_VALOR = {
    "mil": 1_000,
    "millon": 1_000_000, "millones": 1_000_000,
    "billon": 1_000_000_000_000, "billones": 1_000_000_000_000,
}

TOKEN_A_VALOR = {}
for d in (VEINTI, DIECI, ESPECIALES_11_15, DECENAS, UNIDADES, CENTENAS, MULTIPLICADORES_VALOR):
    TOKEN_A_VALOR.update(d)

MULT_SET = set(MULTIPLICADORES_VALOR.keys())
CONECTORES = {"y", "e"}


def _norm(t: str) -> str:
    return (
        t.lower()
        .replace("á", "a").replace("é", "e").replace("í", "i")
        .replace("ó", "o").replace("ú", "u")
    )


def palabras_a_entero(texto: str) -> int:
    tokens = [_norm(t) for t in texto.split() if _norm(t) not in CONECTORES]
    if not tokens:
        raise ValueError("Entrada vacía")

    total = 0
    actual = 0
    max_mult_visto = 1
    mult_pendiente = None

    for tok in tokens:
        if tok not in TOKEN_A_VALOR:
            raise ValueError(f"Token desconocido: {tok}")

        if tok in MULT_SET:
            val = MULTIPLICADORES_VALOR[tok]
            if actual == 0:
                if mult_pendiente is not None:
                    if val > mult_pendiente:
                        mult_pendiente *= val
                    else:
                        total += mult_pendiente
                        mult_pendiente = val
                else:
                    mult_pendiente = val
            else:
                if mult_pendiente is not None:
                    total += mult_pendiente
                    mult_pendiente = None
                if val > max_mult_visto:
                    total += actual * val
                    actual = 0
                    max_mult_visto = val
                else:
                    actual *= val
        else:
            if mult_pendiente is not None:
                total += mult_pendiente
                mult_pendiente = None
            actual += TOKEN_A_VALOR[tok]

    if mult_pendiente is not None:
        total += mult_pendiente
    total += actual
    return total


MAPA_GRAMATICA = {
    "punto y coma": "punto y coma",
    "puntoycoma": "punto y coma",
    "punto coma": "punto y coma",
    "coma": "coma",
    "abro parentesis": "abro parentesis",
    "abro paréntesis": "abro parentesis",
    "cierro parentesis": "cierro parentesis",
    "cierro paréntesis": "cierro parentesis",
    "punto": "punto",
    "mas": "mas", "más": "mas",
    "menos": "menos",
    "por": "multiplicado",
    "multiplicado por": "multiplicado",
    "dividido": "dividido",
    "igual": "igual",
    "y": "y",
    "mayor que": "mayor",
    "menor que": "menor",
    "mayor igual": "mayor igual",
    "menor igual": "menor igual",
    "mayor o igual": "mayor igual",
    "menor o igual": "menor igual",
    "distinto": "distinto",
    "diferente": "distinto",
    "declaro": "declaro",
    "declaró": "declaro",
    "declaro entero": "declaro entero",
    "declaro flotante": "declaro flotante",
    "declaro doble": "declaro doble",
    "declaro cadena": "declaro cadena",
    "la variable": "la variable",
    "las variables": "las variables",
    "la funcion": "la funcion",
    "la función": "la funcion",
    "con parametros": "con parametros",
    "con parámetros": "con parametros",
    "comienza": "comienza",
    "termina": "termina",
    "si": "si",
    "entonces": "entonces",
    "sino": "sino",
    "mientras": "mientras",
    "imprimo": "imprimo",
    "devuelvo": "devuelvo",
    "retorno": "devuelvo",
    "revolea": "devuelvo",
    "lanza": "devuelvo",
    "devolveme": "devuelvo",
    "invoco": "invoco",
    "llamo a": "invoco",
    "asigno": "le asigno",
    "asignó": "le asigno",
    "le asigno": "le asigno",
    "le asignó": "le asigno",
    "tipos": "entero flotante doble cadena",
}

CLAVE_ORDEN = sorted(MAPA_GRAMATICA.keys(), key=len, reverse=True)
PATRON_GRAMATICA = re.compile(
    r"(?<!\w)(" + "|".join(re.escape(k) for k in CLAVE_ORDEN) + r")(?!\w)"
)

PROMPT_INICIAL = (
    "declaro entero flotante doble cadena la variable las variables "
    "la funcion con parametros comienza termina si entonces sino mientras "
    "imprimo devuelvo invoco le asigno abro parentesis cierro parentesis "
    "punto y coma coma mayor menor distinto igual mas menos multiplicado dividido"
)


def normalizar_para_lexer(texto_crudo: str) -> str:
    t = texto_crudo.lower().strip()

    # Limpia signos de puntuación que agrega Whisper sin romper decimales (ej: 3.14)
    t = re.sub(r"[¿?¡!;:]+", " ", t)
    t = re.sub(r"(?<!\d)[.,]|[.,](?!\d)", " ", t)
    t = re.sub(r"\s+", " ", t).strip()

    # Reemplazo único por palabra completa
    t = PATRON_GRAMATICA.sub(lambda m: MAPA_GRAMATICA[m.group(0)], t)

    # Números en palabras -> dígitos
    tokens = t.split()
    i = 0
    while i < len(tokens):
        convertido = False
        for j in range(len(tokens), i, -1):
            if _norm(tokens[i]) in CONECTORES or _norm(tokens[j - 1]) in CONECTORES:
                continue
            span = " ".join(tokens[i:j])
            try:
                valor = palabras_a_entero(span)
                tokens[i:j] = [str(valor)]
                convertido = True
                break
            except ValueError:
                continue
        if not convertido:
            i += 1

    return " ".join(tokens)


# ──────────────────────────────────────────────────────────────
# 2. WORKER FASTER-WHISPER PARA PYSIDE6
# ──────────────────────────────────────────────────────────────

class TranscripcionWorker(QObject):
    estado = Signal(str)
    modelo_listo = Signal(object)
    terminado = Signal(str, str)  # (texto_crudo, texto_normalizado)
    error = Signal(str)
    finalizado = Signal()

    def __init__(
        self,
        audio: np.ndarray,
        modelo=None,
        tamanio_modelo: str = "base",
        usar_vad: bool = True,
        prompt_inicial: str = PROMPT_INICIAL,
    ):
        super().__init__()
        self.audio = audio
        self.modelo = modelo
        self.tamanio_modelo = tamanio_modelo
        self.usar_vad = usar_vad
        self.prompt_inicial = prompt_inicial

    def ejecutar(self):
        try:
            if self.modelo is None:
                self.estado.emit(f"Cargando Whisper '{self.tamanio_modelo}'...")
                self.modelo = WhisperModel(
                    self.tamanio_modelo,
                    device="cpu",
                    compute_type="int8",
                )
                self.modelo_listo.emit(self.modelo)

            self.estado.emit("Transcribiendo...")
            segmentos, _ = self.modelo.transcribe(
                self.audio,
                language="es",
                beam_size=5,
                vad_filter=self.usar_vad,
                initial_prompt=self.prompt_inicial or None,
            )
            texto_crudo = " ".join(seg.text.strip() for seg in segmentos).strip()
            texto_norm = normalizar_para_lexer(texto_crudo) if texto_crudo else ""
            self.terminado.emit(texto_crudo, texto_norm)
        except Exception as exc:
            self.error.emit(str(exc))
        finally:
            self.finalizado.emit()