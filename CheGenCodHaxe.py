from CheNodosAST import *
from pathlib import Path

class CheGenCodHaxe:
    def __init__(self):
        self.tipos = {"entero": "Int", "flotante": "Float",
                      "doble": "Float", "cadena": "String"}
        self.lineas = []
        self.nivel = 0
        self.variables = {}      # nombre -> tipo Haxe, igual que en el LLVM
        self.funciones = {}
        self.globales = {}
        self.tipo_retorno_haxe = None
        self.en_funcion = False
    def emitir(self, linea):
        self.lineas.append("  " * self.nivel + linea)
    def compilar(self, ast, ruta):
        nuevaRuta = Path(ruta)
        nuevaRuta.parent.mkdir(parents=True, exist_ok=True)
        nuevaRuta.write_text(self.generar_programa(ast), encoding="utf-8")
    def generar_programa(self, ast):
        self.emitir("class Main {")
        self.nivel += 1

        # Fase 1: tipos de retorno, para poder tipar las invocaciones
        for instruccion in ast:
            if isinstance(instruccion, DeclaracionFuncion):
                self.funciones[instruccion.nombre] = self._tipo_haxe(instruccion.tipo)

        # Fase 2: globales como static var
        self._declarar_globales(ast)

        # Fase 3: cuerpos de funciones
        for instruccion in ast:
            if isinstance(instruccion, DeclaracionFuncion):
                self.generar_funcion(instruccion)

        # Fase 4: main
        self.emitir("static function main() {")
        self.nivel += 1
        for instruccion in ast:
            if not isinstance(instruccion, DeclaracionFuncion):
                self.generar_instruccion(instruccion)
        self.nivel -= 1
        self.emitir("}")

        self.nivel -= 1
        self.emitir("}")
        return "\n".join(self.lineas)

    def _declarar_globales(self, instrucciones):
        for tipo_che, nombre in self._recolectar_declaraciones(instrucciones):
            if nombre in self.globales:
                continue
            self.globales[nombre] = self._tipo_haxe(tipo_che)
            self.emitir(
                f"static var {nombre}:{self._tipo_haxe(tipo_che)}"
                f" = {self._valor_inicial(tipo_che)};"
            )
    def _recolectar_declaraciones(self, instrucciones, destino=None):
        if destino is None:
            destino = []
        for instruccion in instrucciones:
            if isinstance(instruccion, Declaracion):
                for nombre in instruccion.lista_variables:
                    destino.append((instruccion.tipo, nombre))
            elif isinstance(instruccion, InstruccionSi):
                self._recolectar_declaraciones(instruccion.bloqueverdadero, destino)
                if instruccion.bloquefalso is not None:
                    self._recolectar_declaraciones(instruccion.bloquefalso, destino)
            elif isinstance(instruccion, InstruccionMientras):
                self._recolectar_declaraciones(instruccion.cuerpo, destino)
        return destino
    def _tipo_haxe(self, tipo_che):
        return self.tipos[tipo_che]

    def _valor_inicial(self, tipo_che):
        if tipo_che == "cadena":
            return '""'
        if tipo_che in ("flotante", "doble"):
            return "0.0"
        return "0"

    def _texto(self, valor):
        escapado = valor.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escapado}"'
    def _reservar_locales(self, instrucciones):
        for tipo_che, nombre in self._recolectar_declaraciones(instrucciones):
            if nombre in self.variables:
                continue
            self.emitir(
                f"var {nombre}:{self._tipo_haxe(tipo_che)}"
                f" = {self._valor_inicial(tipo_che)};"
            )
            self.variables[nombre] = self._tipo_haxe(tipo_che)
    def _tipo_expresion(self, nodo):
        comparadores = ("menor", "mayor", "igual", "menor igual", "mayor igual", "distinto")
        if isinstance(nodo, Valor):
            return self._tipo_haxe(nodo.tipo)
        if isinstance(nodo, Variable):
            return self._tipo_de(nodo.nombre)
        if isinstance(nodo, Negativo):
            return self._tipo_expresion(nodo.valor)
        if isinstance(nodo, BinOp):
            operador = nodo.operador.lower()
            if operador in comparadores:
                return "Bool"
            izq = self._tipo_expresion(nodo.valora)
            der = self._tipo_expresion(nodo.valorb)
            if "Float" in (izq, der) or operador == "dividido":
                return "Float"
            return "Int"
        if isinstance(nodo, Invocacion):
            return self.funciones.get(nodo.nombre)
        return None
    def _convertir(self, expresion, tipo_origen, tipo_destino):
        if tipo_destino == "Int" and tipo_origen == "Float":
            return f"Std.int({expresion})"
        return expresion

    def _tipo_de(self, nombre):
        if nombre in self.variables:
            return self.variables[nombre]
        return self.globales.get(nombre)
        # ------------- el dispatcher -------------

    def generar_instruccion(self, nodo):
        if isinstance(nodo, Declaracion):
            self.generar_declaracion(nodo)
        elif isinstance(nodo, Asignacion):
            self.generar_asignacion(nodo)
        elif isinstance(nodo, Imprimir):
            self.generar_imprimir(nodo)
        elif isinstance(nodo, DeclaracionFuncion):
            self.generar_funcion(nodo)
        elif isinstance(nodo, Retorno):
            self.generar_retorno(nodo)
        elif isinstance(nodo, Invocacion):
            self.emitir(f"{self.generar_expresion(nodo)};")
        elif isinstance(nodo, InstruccionSi):
            self.generar_si(nodo)
        elif isinstance(nodo, InstruccionMientras):
            self.generar_mientras(nodo)
        else:
            raise Exception(f"Instruccion no soportada en Haxe: {type(nodo).__name__}")
    def generar_mientras(self, nodo):
        condicion = self.generar_expresion(nodo.condicion)

        self.emitir(f"while {condicion} {{")
        self.nivel += 1
        for instruccion in nodo.cuerpo:
            self.generar_instruccion(instruccion)
        self.nivel -= 1
        self.emitir("}")
    def generar_funcion(self, nodo):
        tipo_ret = self._tipo_haxe(nodo.tipo)
        params = ", ".join(
            f"{nombre}:{self._tipo_haxe(tipo_param)}"
            for tipo_param, nombre in nodo.parametros
        )

        self.emitir(f"static function {nodo.nombre}({params}):{tipo_ret} {{")
        self.nivel += 1

        anteriores = self.variables
        self.variables = {
            nombre: self._tipo_haxe(tipo_param)
            for tipo_param, nombre in nodo.parametros
        }
        anterior_retorno = self.tipo_retorno_haxe
        self.tipo_retorno_haxe = tipo_ret
        self.en_funcion = True

        self._reservar_locales(nodo.cuerpo)

        for instruccion in nodo.cuerpo:
            self.generar_instruccion(instruccion)

        self.en_funcion = False
        self.variables = anteriores
        self.tipo_retorno_haxe = anterior_retorno
        self.nivel -= 1
        self.emitir("}")
    def generar_retorno(self, nodo):
        expresion = self.generar_expresion(nodo.valor)
        expresion = self._convertir(expresion, self._tipo_expresion(nodo.valor), self.tipo_retorno_haxe)
        self.emitir(f"return {expresion};")
    def generar_si(self, nodo):
        condicion = self.generar_expresion(nodo.condicion)

        # generar_expresion ya devuelve las binarias entre paréntesis,
        # así que esto sale "if (n < 1) {" limpio.
        self.emitir(f"if {condicion} {{")
        self.nivel += 1
        for instruccion in nodo.bloqueverdadero:
            self.generar_instruccion(instruccion)
        self.nivel -= 1

        if nodo.bloquefalso:
            self.emitir("} else {")
            self.nivel += 1
            for instruccion in nodo.bloquefalso:
                self.generar_instruccion(instruccion)
            self.nivel -= 1

        self.emitir("}")
    def generar_declaracion(self, nodo):
        if not self.en_funcion:
            return  # ya es un static var

        tipo_haxe = self._tipo_haxe(nodo.tipo)
        for nombre in nodo.lista_variables:
            self.emitir(f"var {nombre}:{tipo_haxe} = {self._valor_inicial(nodo.tipo)};")
            self.variables[nombre] = tipo_haxe

    def generar_asignacion(self, nodo):
        tipo_destino = self._tipo_de(nodo.id)
        if tipo_destino is None:
            raise Exception(f"Variable no declarada: {nodo.id}")

        expresion = self.generar_expresion(nodo.valor)
        expresion = self._convertir(expresion, self._tipo_expresion(nodo.valor), tipo_destino)
        self.emitir(f"{nodo.id} = {expresion};")

    def generar_imprimir(self, nodo):
        if isinstance(nodo.valor, str):
            self.emitir(f"Sys.println({self._texto(nodo.valor)});")
        else:
            self.emitir(f"Sys.println({self.generar_expresion(nodo.valor)});")

        # ------------- expresiones -------------

    OPERADORES = {
        "mas": "+", "menos": "-", "multiplicado": "*", "dividido": "/",
        "menor": "<", "mayor": ">", "igual": "==",
        "menor igual": "<=", "mayor igual": ">=", "distinto": "!=",
    }

    def generar_expresion(self, nodo):
        if isinstance(nodo, Valor):
            if nodo.tipo == "cadena":
                return self._texto(nodo.valor)
            return str(nodo.valor)
        if isinstance(nodo, Invocacion):
            args = ", ".join(self.generar_expresion(argumento) for argumento in nodo.argumentos)
            return f"{nodo.nombre}({args})"

        if isinstance(nodo, Variable):
            return nodo.nombre.replace("::", "_")

        if isinstance(nodo, Negativo):
            return f"(-{self.generar_expresion(nodo.valor)})"

        if isinstance(nodo, BinOp):
            operador = self.OPERADORES[nodo.operador.lower()]
            izq = self.generar_expresion(nodo.valora)
            der = self.generar_expresion(nodo.valorb)
            # siempre paréntesis: no dependemos de la precedencia de Haxe
            return f"({izq} {operador} {der})"

        raise Exception(f"Expresion no soportada en Haxe: {type(nodo).__name__}")