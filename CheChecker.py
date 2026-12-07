from CheNodosAST import *

class SemanticError(Exception):
    pass


class CheckProgramVisitor(NodeVisitor):

    def __init__(self):
        # Tabla de símbolos: { nombre_variable: nodo_Declaracion }
        self.symbols = {}
        self.tipo_retorno_actual = None
        # Tenemos una tabla de ambitos
        self.scope = []

        self.errores = []

        # Tipos permitidos según tu CheLexer
        self.tipos_validos = {"entero", "flotante", "doble", "cadena"}
        self.tipos_numericos = {"entero", "flotante", "doble"}

    def mangle(self, nombre):
        return "::".join(self.scope + [nombre])
        #Te hace el mangling sumando el scope

    def declarar(self, nombre, entrada, lineno):
        clave = self.mangle(nombre)  # solo el scope ACTUAL
        if clave in self.symbols:
            previa = self.symbols[clave]
            msg = f" en la línea {previa.lineno}" if getattr(previa, "lineno", None) else ""
            self.registrar_error(lineno, f"'{nombre}' ya fue declarado{msg}.")
            return False
        self.symbols[clave] = entrada
        return True
        #Si se puede declarar la guarda en la tabla y te devuelve true

    def buscar(self, nombre):
        # de adentro hacia afuera: f::a, después a
        for i in range(len(self.scope), -1, -1):
            clave = "::".join(self.scope[:i] + [nombre])
            if clave in self.symbols:
                return self.symbols[clave]
        return None
        #Le das el identificador y te busca en la tabla de simbolos de adentro pa fuera

    def registrar_error(self, lineno, mensaje):
        if lineno is not None:
            self.errores.append(f"Error semántico (línea {lineno}): {mensaje}")
        else:
            self.errores.append(f"Error semántico: {mensaje}")

    # =========================================================
    # 1. Declaración y Asignación
    # =========================================================

    def visit_Declaracion(self, node):
        if node.tipo not in self.tipos_validos:
            self.registrar_error(node.lineno, f"Tipo de dato desconocido '{node.tipo}'.")
            return

        for nombre in node.lista_variables:
            self.declarar(nombre, node, node.lineno)

    def visit_Retorno(self, node):
        self.visit(node.valor)
        if self.tipo_retorno_actual is None:
            self.registrar_error(node.lineno, "No se puede usar 'devuelvo' fuera de una función.")
            return

        tipo_val = getattr(node.valor, "tipo", None)
        if tipo_val is not None and tipo_val != self.tipo_retorno_actual:
            self.registrar_error(
                node.lineno,
                f"Se retorna '{tipo_val}' en una función que declara '{self.tipo_retorno_actual}'."
            )

    def _retorna_siempre(self, bloque):
        """True si TODOS los caminos del bloque terminan en un 'devuelvo'."""
        if not isinstance(bloque, list):
            bloque = [bloque]
        for instruccion in bloque:
            if isinstance(instruccion, Retorno):
                return True
            # Un 'si' garantiza retorno solo si tiene 'sino' y ambos lados retornan.
            if isinstance(instruccion, InstruccionSi) and instruccion.bloquefalso is not None:
                if self._retorna_siempre(instruccion.bloqueverdadero) and \
                        self._retorna_siempre(instruccion.bloquefalso):
                    return True
            # Un 'mientras' puede ejecutarse cero veces: nunca garantiza retorno.
        return False
    def visit_Asignacion(self, node):
        self.visit(node.valor)
        node.tipo = None
        entrada = self.buscar(node.id)
        if entrada is None:
            self.registrar_error(node.lineno, f"La variable '{node.id}' no fue declarada antes de asignarle un valor.")
            return

        if entrada.tipoDeclaracion != "Variable":
            self.registrar_error(node.lineno, "No se puede asignar un valor a una función.")
            return

        tipo_var = entrada.tipo
        tipo_val = getattr(node.valor, "tipo", None)

        # Si tipo_val es None, hubo un error previo en la expresión y ya se reportó
        if tipo_val is not None:
            if tipo_var == tipo_val:
                node.tipo = tipo_var
            # Permitimos asignar un entero a una variable flotante o doble
            elif tipo_var in ("flotante", "doble") and tipo_val in ("entero", "flotante", "doble"):
                node.tipo = tipo_var
            else:
                self.registrar_error(
                    node.lineno,
                    f"No se puede asignar un valor de tipo '{tipo_val}' a la variable '{node.id}' de tipo '{tipo_var}'."
                )

    # =========================================================
    # 1.b Declaración de funciones
    # =========================================================

    def visit_DeclaracionFuncion(self, node):
        if node.tipo not in self.tipos_validos:
            self.registrar_error(node.lineno, f"Tipo de retorno desconocido '{node.tipo}'.")
            return

        # la función se registra en el scope DONDE SE DECLARA
        if not self.declarar(node.nombre, node, node.lineno):
            return

        # el cuerpo tiene su propio scope
        anterior = self.tipo_retorno_actual
        self.tipo_retorno_actual = node.tipo
        self.scope.append(node.nombre)
        try:
            for tipo_param, nombre_param in node.parametros:
                self.declarar(
                    nombre_param,
                    Declaracion(tipo_param, [nombre_param], lineno=node.lineno),
                    node.lineno
                )
            self.visit(node.cuerpo)

            if not self._retorna_siempre(node.cuerpo):
                self.registrar_error(
                    node.lineno,
                    f"La función '{node.nombre}' declara retorno de tipo '{node.tipo}' "
                    f"pero no retorna un valor en todos sus caminos."
                )
        finally:
            self.scope.pop()
            self.tipo_retorno_actual = anterior

    # =========================================================
    # 2. Expresiones: Valores, Variables, Negativo y BinOp
    # =========================================================

    def visit_Valor(self, node):
        # Si en el parser le pasaron tipo=None, lo deducimos del valor de Python
        if not node.tipo:
            if isinstance(node.valor, int):
                node.tipo = "entero"
            elif isinstance(node.valor, float):
                node.tipo = "flotante"
            elif isinstance(node.valor, str):
                node.tipo = "cadena"

    def visit_Variable(self, node):
        entrada = self.buscar(node.nombre)
        if entrada is None:
            node.tipo = None
            self.registrar_error(node.lineno, f"La variable '{node.nombre}' no fue declarade.")
        elif entrada.tipoDeclaracion != "Variable":
            node.tipo = None
            self.registrar_error(node.lineno, f"'{node.nombre}' es una función, no una variable.")
        else:
            node.tipo = entrada.tipo

    def visit_Negativo(self, node):
        self.visit(node.valor)
        node.tipo = None

        tipo_hijo = getattr(node.valor, "tipo", None)
        if tipo_hijo is not None:
            if tipo_hijo in self.tipos_numericos:
                node.tipo = tipo_hijo
            else:
                self.registrar_error(
                    node.lineno,
                    f"No se puede aplicar el operador negativo ('menos') a un valor de tipo '{tipo_hijo}'."
                )

    def visit_BinOp(self, node):
        self.visit(node.valora)
        self.visit(node.valorb)
        node.tipo = None

        t_izq = getattr(node.valora, "tipo", None)
        t_der = getattr(node.valorb, "tipo", None)

        # Si alguno de los operandos falló antes, cortamos acá para no tirar errores en cascada
        if t_izq is None or t_der is None:
            return

        op = node.operador.lower()

        # Operaciones aritméticas
        if op in ("mas", "menos", "multiplicado", "dividido"):
            if t_izq in self.tipos_numericos and t_der in self.tipos_numericos:
                # Chequeo de división por cero literal (ej: x dividido 0)
                if op == "dividido" and isinstance(node.valorb, Valor) and node.valorb.valor == 0:
                    self.registrar_error(node.lineno, "División por cero detectada.")
                    return

                # Promoción de tipos: doble > flotante > entero
                if "doble" in (t_izq, t_der):
                    node.tipo = "doble"
                elif "flotante" in (t_izq, t_der):
                    node.tipo = "flotante"
                else:
                    node.tipo = "entero"
            else:
                self.registrar_error(
                    node.lineno,
                    f"Operación '{op}' no soportada entre '{t_izq}' y '{t_der}'."
                )

        # Operaciones de comparación
        elif op in ("menor", "mayor", "igual", "menor igual", "mayor igual", "distinto"):
            if t_izq in self.tipos_numericos and t_der in self.tipos_numericos:
                node.tipo = "booleano"
            elif op in ("igual", "distinto") and t_izq == "cadena" and t_der == "cadena":
                node.tipo = "booleano"
            else:
                self.registrar_error(
                    node.lineno,
                    f"Comparación '{op}' no soportada entre '{t_izq}' y '{t_der}'."
                )
        else:
            self.registrar_error(node.lineno, f"Operador desconocido '{node.operador}'.")

    # =========================================================
    # 3. Control de Flujo, Imprimir e Invocación
    # =========================================================

    def visit_InstruccionSi(self, node):
        self.visit(node.condicion)
        cond_tipo = getattr(node.condicion, "tipo", None)

        if cond_tipo is not None and cond_tipo != "booleano":
            self.registrar_error(
                node.lineno,
                f"La condición del 'si' debe ser booleana, pero se obtuvo '{cond_tipo}'."
            )

        self.visit(node.bloqueverdadero)
        if node.bloquefalso:
            self.visit(node.bloquefalso)

    def visit_InstruccionMientras(self, node):
        self.visit(node.condicion)
        cond_tipo = getattr(node.condicion, "tipo", None)

        if cond_tipo is not None and cond_tipo != "booleano":
            self.registrar_error(
                node.lineno,
                f"La condición del 'mientras' debe ser booleana, pero se obtuvo '{cond_tipo}'."
            )

        self.visit(node.cuerpo)

    def visit_Imprimir(self, node):
        # Si desde el parser mandaron un string crudo (CADENA), es válido directo
        if isinstance(node.valor, str):
            node.tipo = "cadena"
        else:
            # Si es una variable o expresión (ej: a mas b), la visitamos para validar que exista
            self.visit(node.valor)
            node.tipo = getattr(node.valor, "tipo", None)

    def visit_Invocacion(self, node):
        entrada = self.buscar(node.nombre)
        if entrada is None:
            node.tipo = None
            self.registrar_error(node.lineno, f"La función '{node.nombre}' no fue declarada.")
            return

        if entrada.tipoDeclaracion != "Funcion":
            node.tipo = None
            self.registrar_error(node.lineno, f"'{node.nombre}' no es una función.")
            return

        node.tipo = entrada.tipo

        for argumento in node.argumentos:
            self.visit(argumento)

        parametros = entrada.parametros
        if len(node.argumentos) != len(parametros):
            self.registrar_error(
                node.lineno,
                f"La función '{node.nombre}' espera {len(parametros)} argumento(s) y recibió {len(node.argumentos)}."
            )
            return

        for (tipo_param, _), argumento in zip(parametros, node.argumentos):
            tipo_arg = getattr(argumento, "tipo", None)
            if tipo_arg is None:
                continue
            if tipo_arg == tipo_param:
                continue
            if tipo_param in ("flotante", "doble") and tipo_arg in ("entero", "flotante", "doble"):
                continue
            self.registrar_error(
                argumento.lineno,
                f"El argumento de tipo '{tipo_arg}' no coincide con el parámetro de tipo '{tipo_param}' de '{node.nombre}'."
            )


# =========================================================
# Función auxiliar para llamarlo desde main.py
# =========================================================

def check_program(ast):
    checker = CheckProgramVisitor()
    checker.visit(ast)
    if checker.errores:
        raise SemanticError("\n".join(checker.errores))
    return checker.symbols