#!/usr/bin/env python3
"""
voz_main.py — Entrada por voz en vivo para CheCompiler
Requisitos: pip install vosk sounddevice
Modelo: descargar vosk-model-small-es-0.42 desde https://alphacephei.com/vosk/models
        y descomprimir en ./vosk-model-small-es-0.42 (o pasar ruta con --modelo)
"""

import sys
import os
import json
import queue
import subprocess
import re
from pathlib import Path

# Asegurar que el compilador sea importable
sys.path.insert(0, str(Path(__file__).parent.parent))  # ajusta si movés el archivo

try:
    import sounddevice as sd
    import numpy as np
    import sherpa_onnx
except ImportError:
    print("❌ Faltan dependencias: pip install sherpa-onnx sounddevice numpy")
    sys.exit(1)

# ──────────────────────────────────────────────────────────────
# 1. PARSER DE NÚMEROS EN ESPAÑOL (el que probamos)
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
    return (t.lower()
        .replace("á", "a").replace("é", "e").replace("í", "i")
        .replace("ó", "o").replace("ú", "u"))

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
                    if max_mult_visto < mult_pendiente:
                        total += mult_pendiente
                    else:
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
                if max_mult_visto < mult_pendiente:
                    total += mult_pendiente
                else:
                    total += mult_pendiente
                mult_pendiente = None
            actual += TOKEN_A_VALOR[tok]

    if mult_pendiente is not None:
        if max_mult_visto < mult_pendiente:
            total += mult_pendiente
        else:
            total += mult_pendiente
    total += actual
    return total


# ──────────────────────────────────────────────────────────────
# 2. NORMALIZADOR DE TU GRAMÁTICA
# ──────────────────────────────────────────────────────────────

MAPA_GRAMATICA = {
    # Tokens de control
    "punto y coma": "punto y coma",
    "puntoycoma": "punto y coma",
    "punto coma": "punto y coma",
    "coma": "coma",
    "abro parentesis": "abro parentesis",
    "abro paréntesis": "abro parentesis",
    "cierro parentesis": "cierro parentesis",
    "cierro paréntesis": "cierro parentesis",
    "punto": "punto",
    # Operadores
    "mas": "mas", "más": "mas",
    "menos": "menos",
    "por": "multiplicado",
    "multiplicado por": "multiplicado",
    "dividido": "dividido",
    "igual": "igual",
    "y": "y",
    # Comparadores
    "mayor que": "mayor",
    "menor que": "menor",
    "mayor igual": "mayor igual",
    "menor igual": "menor igual",
    "mayor o igual": "mayor igual",
    "menor o igual": "menor igual",
    "distinto": "distinto",
    "diferente": "distinto",
    # Palabras clave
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

# Ordenar claves por longitud descendente para que "declaro entero" gane sobre "declaro"
CLAVE_ORDEN = sorted(MAPA_GRAMATICA.keys(), key=len, reverse=True)

def normalizar_para_lexer(texto_crudo: str) -> str:
    """
    1. Reemplazos fijos de gramática (ordenados por longitud)
    2. Detecta spans numéricos y los convierte a dígitos
    """
    t = texto_crudo.lower().strip()

    # 0. Sacar puntuación que mete el reconocedor de voz (no toca la palabra "coma")
    t = re.sub(r"[,.;:!?¡¿]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()

    # 1. Reemplazos fijos
    for k in CLAVE_ORDEN:
        v = MAPA_GRAMATICA[k]
        t = t.replace(k, v)

    # 2. Números en palabras -> dígitos (ventana deslizante simple)
    tokens = t.split()
    i = 0
    while i < len(tokens):
        # Intentar la ventana más larga posible primero
        convertido = False
        for j in range(len(tokens), i, -1):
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
# 3. LISTENER VOSK (micrófono en vivo)
# ──────────────────────────────────────────────────────────────

COLA_AUDIO = queue.Queue()

def callback_audio(indata, frames, time, status):
    if status:
        print(f"⚠️ Audio status: {status}")
    COLA_AUDIO.put(bytes(indata))

def escuchar_vivo(modelo_dir: str, samplerate: int = 16000):
    """
    Generador que yield frases completas reconocidas (sherpa-onnx streaming).
    """
    modelo_path = Path(modelo_dir).resolve()
    if not modelo_path.exists():
        raise FileNotFoundError(f"Modelo sherpa-onnx no encontrado en: {modelo_path}")

    print(f"🔄 Cargando modelo sherpa-onnx desde {modelo_path}...")
    recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(modelo_path / "tokens.txt"),
        encoder=str(modelo_path / "encoder.onnx"),
        decoder=str(modelo_path / "decoder.onnx"),
        joiner=str(modelo_path / "joiner.onnx"),
        num_threads=2,
        sample_rate=samplerate,
        feature_dim=80,
        decoding_method="greedy_search",
        provider="cpu",
        enable_endpoint_detection=True,
        rule1_min_trailing_silence=2.4,
        rule2_min_trailing_silence=1.2,
        rule3_min_utterance_length=300,
    )
    stream = recognizer.create_stream()

    print("🎙️  Escuchando... (Ctrl+C para salir)")
    print("    Decí cosas como:")
    print('    "declaro entero la variable a punto y coma"')
    print('    "a le asigno diez punto y coma"')
    print('    "imprimo abro parentesis a cierro parentesis punto y coma"')
    print()

    # Listar dispositivos de entrada disponibles
    print("\n🎤 Dispositivos de entrada disponibles:")
    dispositivos = sd.query_devices()
    for i, d in enumerate(dispositivos):
        if d['max_input_channels'] > 0:
            marca = " ▸ DEFAULT" if i == sd.default.device[0] else ""
            print(f"  [{i}] {d['name']}{marca}")

    while True:
        try:
            entrada = input("\n🎤 Elegí el número del micrófono (Enter = default): ").strip()
            if entrada == "":
                device_id = None
                break
            device_id = int(entrada)
            if device_id < 0 or device_id >= len(dispositivos):
                print("❌ Número inválido, probá de nuevo.")
                continue
            if dispositivos[device_id]['max_input_channels'] == 0:
                print("❌ Ese dispositivo no tiene entrada de audio.")
                continue
            break
        except ValueError:
            print("❌ Ingresá un número válido.")

    mostrado = ""
    with sd.RawInputStream(samplerate=samplerate, blocksize=1600, dtype='int16',
                           channels=1, callback=callback_audio, device=device_id):
        while True:
            data = COLA_AUDIO.get()
            muestras = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
            stream.accept_waveform(samplerate, muestras)

            while recognizer.is_ready(stream):
                recognizer.decode_stream(stream)

            texto = recognizer.get_result(stream)

            if texto and texto != mostrado:
                if texto.startswith(mostrado):
                    print(texto[len(mostrado):], end="", flush=True)
                else:
                    print(f"\r  ... {texto}", end="", flush=True)
                mostrado = texto

            if recognizer.is_endpoint(stream):
                reconocido = texto.strip()
                if reconocido:
                    print()
                recognizer.reset(stream)
                mostrado = ""
                if reconocido:
                    yield reconocido

# ──────────────────────────────────────────────────────────────
# 4. PIPELINE DEL COMPILADOR (tuyo, sin cambios)
# ──────────────────────────────────────────────────────────────

from CheLexer import CheLexer
from CheParser import CheParser
from CheChecker import check_program, SemanticError
from CheGenCodIR import CodeGenerator
import CheCompiladorLLVM

SALIDA_DIR = Path(__file__).parent / "salida"
SALIDA_DIR.mkdir(exist_ok=True)

def compilar_y_ejecutar(texto_normalizado: str) -> bool:
    """
    Intenta compilar y ejecutar. Devuelve True si todo OK.
    """
    print(f"\n📝 Normalizado: {texto_normalizado}")

    try:
        # Lexer + Parser
        tokens = CheLexer().tokenize(texto_normalizado)
        ast = CheParser().parse(tokens)

        # Checker semántico
        check_program(ast)

        # Codegen LLVM
        generador = CodeGenerator()
        modulo = generador.generar_programa(ast)

        # Compilar a .exe
        exe_path = SALIDA_DIR / "voz_exec.exe"
        print("🔨 Compilando a ejecutable...")
        ruta = CheCompiladorLLVM.compilar(modulo, str(exe_path))

        # Ejecutar
        print("▶️  Ejecutando...")
        result = subprocess.run([str(ruta)], capture_output=True, text=True, timeout=10)
        if result.stdout:
            print(f"📤 Salida:\n{result.stdout}")
        if result.stderr:
            print(f"⚠️  Stderr: {result.stderr}")

        return True

    except SemanticError as e:
        print(f"❌ Error semántico:\n{e}")
    except Exception as e:
        print(f"❌ Error: {type(e).__name__}: {e}")

    return False


# ──────────────────────────────────────────────────────────────
# 5. MAIN
# ──────────────────────────────────────────────────────────────

def main():
    import argparse
    parser = argparse.ArgumentParser(description="CheCompiler por voz (sherpa-onnx)")
    parser.add_argument("--modelo",
                        default="models/sherpa-onnx-streaming-zipformer-es-kroko-2025-08-06",
                        help="Ruta a la carpeta del modelo sherpa-onnx")
    parser.add_argument("--samplerate", type=int, default=16000,
                        help="Sample rate del micrófono (default 16000)")
    args = parser.parse_args()

    modelo_path = Path(args.modelo).resolve()
    if not modelo_path.exists():
        # Buscar en directorios comunes
        for base in [Path.cwd(), Path(__file__).parent, Path.home()]:
            cand = base / args.modelo
            if cand.exists():
                modelo_path = cand
                break

    if not modelo_path.exists():
        print(f"❌ Modelo no encontrado: {modelo_path}")
        print("   Descargalo de: https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-es-kroko-2025-08-06")
        print("   Descargá encoder.onnx, decoder.onnx, joiner.onnx y tokens.txt en esa carpeta")
        sys.exit(1)

    print("=" * 60)
    print("🎤 CheCompiler Voice — Modo micrófono en vivo")
    print("=" * 60)

    try:
        for texto_crudo in escuchar_vivo(str(modelo_path), args.samplerate):
            print(f"\r🗣️  Oído: {texto_crudo}")

            # Normalizar + compilar
            texto_limpio = normalizar_para_lexer(texto_crudo)
            compilar_y_ejecutar(texto_limpio)
            print("\n" + "-" * 60)

    except KeyboardInterrupt:
        print("\n\n👋 Chau!")
    except Exception as e:
        print(f"\n💥 Error fatal: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()