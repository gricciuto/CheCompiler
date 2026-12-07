from CheNodosAST import *
from llvmlite import ir


class CodeGenerator:

    def __init__(self):
        # Modulo LLVM
        self.module = ir.Module(name="programa")
        self.funciones = {} #Relaciona los nombres con los ir de funcion
        # Tipos base
        self.i32 = ir.IntType(32)
        self.i8 = ir.IntType(8)
        self.i1 = ir.IntType(1)
        self.float = ir.FloatType()
        self.double = ir.DoubleType()
        # Declarar printf externo (de C) para que funcione generar_imprimir
        voidptr_ty = self.i8.as_pointer()
        printf_ty = ir.FunctionType(self.i32, [voidptr_ty], var_arg=True)
        self.printf = ir.Function(self.module, printf_ty, name="printf")
        #strcmp para comparar cadenas por contenido (no por puntero)
        strcmp_ty = ir.FunctionType(self.i32, [self.i8.as_pointer(), self.i8.as_pointer()])
        self.strcmp = ir.Function(self.module, strcmp_ty, name="strcmp")
        # Funcion principal
        tipo_funcion = ir.FunctionType(self.i32, [])
        self.funcion = ir.Function(self.module, tipo_funcion, name="main")

        # Bloque inicial
        entry = self.funcion.append_basic_block("entry")
        self.builder = ir.IRBuilder(entry)

        # Tabla de simbolos del scope actual: nombre -> (direccion, tipo LLVM)
        self.variables = {}
        # Variables de nivel superior: existen como globales del modulo y
        # por eso son visibles dentro de las funciones.
        self.globales = {}
        # Distingue declaraciones de main (globales) de las de una funcion (locales)
        self.en_funcion = False
        self.contador_str = 0

        # Formatos globales para printf
        self.fmt_int = self._crear_constante_str("%d\n\0", "fmt_int")
        self.fmt_str = self._crear_constante_str("%s\n\0", "fmt_str")
        self.fmt_float = self._crear_constante_str("%g\n\0", "fmt_float")
        self.str_vacia = self._crear_constante_str("\0", "str_vacia")
    def _convertir_a_tipo(self, valor, tipo_destino):
        """Convierte un valor LLVM (ej: i32) al tipo_destino (ej: float o double) si no coinciden."""
        if valor.type == tipo_destino:
            return valor
        # De entero (i32) a float o double
        if valor.type == self.i32 and tipo_destino in (self.float, self.double):
            return self.builder.sitofp(valor, tipo_destino, name="int_a_float")
        # De float (32 bits) a double (64 bits)
        if valor.type == self.float and tipo_destino == self.double:
            return self.builder.fpext(valor, self.double, name="float_a_double")
        # De double (64 bits) a float (32 bits)
        if valor.type == self.double and tipo_destino == self.float:
            return self.builder.fptrunc(valor, self.float, name="double_a_float")
        if valor.type in (self.float, self.double) and tipo_destino == self.i32:
            return self.builder.fptosi(valor, self.i32, name="float_a_int")
        return valor

    def _obtener_tipo_llvm(self, tipo_str):
        if tipo_str == "entero":
            return self.i32
        elif tipo_str == "flotante":
            return self.float
        elif tipo_str == "doble":
            return self.double
        elif tipo_str == "cadena":
            return self.i8.as_pointer()
        else:
            raise Exception(f"Tipo no soportado en LLVM: {tipo_str}")

    def _buscar_variable(self, nombre):
        """Locales/parametros del scope actual primero, despues los globales."""
        if nombre in self.variables:
            return self.variables[nombre]
        return self.globales.get(nombre)

    def _igualar_tipos_binop(self, izq, der):
        """Si se opera entre int y float/double, promueve ambos al tipo más grande."""
        if izq.type == der.type:
            return izq, der
        if self.double in (izq.type, der.type):
            return self._convertir_a_tipo(izq, self.double), self._convertir_a_tipo(der, self.double)
        if self.float in (izq.type, der.type):
            return self._convertir_a_tipo(izq, self.float), self._convertir_a_tipo(der, self.float)
        return izq, der

    def _crear_constante_str(self, texto, nombre):
        bytes_val = bytearray(texto.encode("utf-8"))
        tipo_arr = ir.ArrayType(self.i8, len(bytes_val))
        var_global = ir.GlobalVariable(self.module, tipo_arr, name=nombre)
        var_global.linkage = "internal"
        var_global.global_constant = True
        var_global.initializer = ir.Constant(tipo_arr, bytes_val)
        return var_global

    # =====================================
    # Declaracion de variables
    # =====================================

    def generar_declaracion(self, nodo):
        tipo_llvm = self._obtener_tipo_llvm(nodo.tipo)
        for nombre in nodo.lista_variables:
            if nombre in self.variables:
                raise Exception(f"Variable ya declarada: {nombre}")

            if self.en_funcion:
                # Local: se reserva en el bloque entry de la funcion para
                # evitar fallos dentro de while/if.
                with self.builder.goto_entry_block():
                    direccion = self.builder.alloca(tipo_llvm, name=nombre)
                    if tipo_llvm == self.i8.as_pointer():
                        cero = ir.Constant(self.i32, 0)
                        ptr_vacio = self.builder.gep(self.str_vacia, [cero, cero], inbounds=True)
                        self.builder.store(ptr_vacio, direccion)
                self.variables[nombre] = (direccion, tipo_llvm)
            else:
                # Global: ya se creo como variable de modulo en la fase previa,
                # asi que main y las funciones comparten la MISMA direccion.
                entrada = self.globales.get(nombre)
                if entrada is None:
                    gv = ir.GlobalVariable(self.module, tipo_llvm, name=f"global_{nombre}")
                    gv.initializer = self._inicial_global(tipo_llvm)
                    entrada = (gv, tipo_llvm)
                    self.globales[nombre] = entrada
                self.variables[nombre] = entrada

    # =====================================
    # Generar expresiones
    # =====================================

    def generar_expresion(self, nodo):
        # Valor constante
        if isinstance(nodo, Valor):
            if nodo.tipo == 'entero':
                return ir.Constant(self.i32, nodo.valor)
            if nodo.tipo == 'flotante':
                return ir.Constant(self.float, nodo.valor)
            if nodo.tipo == 'doble':
                return ir.Constant(self.double, nodo.valor)
            if nodo.tipo == 'cadena':
                datos = bytearray(nodo.valor.encode("utf-8"))
                datos.append(0)
                tipo_string = ir.ArrayType(self.i8, len(datos))
                self.contador_str += 1
                cadena = ir.GlobalVariable(self.module, tipo_string,
                                           name=f"str_{self.contador_str}")
                cadena.linkage = "internal"
                cadena.global_constant = True
                cadena.initializer = ir.Constant(tipo_string, datos)
                cero = ir.Constant(self.i32, 0)
                return self.builder.gep(cadena, [cero, cero], inbounds=True)
            else:
                raise Exception(f"Tipo no soportado: {nodo.tipo}")
        # Variable
        elif isinstance(nodo, Variable):
            entrada = self._buscar_variable(nodo.nombre)
            if entrada is None:
                raise Exception(f"Variable no declarada: {nodo.nombre}")

            direccion, tipo_variable = entrada
            return self.builder.load(direccion, name=f"cargar_{nodo.nombre}")

        # Operacion binaria
        elif isinstance(nodo, BinOp):
            izquierda = self.generar_expresion(nodo.valora)
            derecha = self.generar_expresion(nodo.valorb)
            izquierda, derecha = self._igualar_tipos_binop(izquierda, derecha)
            operador = nodo.operador.lower()

            # La division siempre se calcula en flotante: 5 dividido 2 = 2.5.
            # Al asignar a una variable entera, _convertir_a_tipo trunca con fptosi.
            if operador in ("dividido", "/"):
                tipo_div = self.double if self.double in (izquierda.type, derecha.type) else self.float
                izquierda = self._convertir_a_tipo(izquierda, tipo_div)
                derecha = self._convertir_a_tipo(derecha, tipo_div)

            es_flotante = izquierda.type in (self.float, self.double)
            # En el caso de que sea una operacion entre flotantes hay que crear otro builder
            if es_flotante :
                if operador == "mas":
                    return self.builder.fadd(izquierda, derecha)
                elif operador == "menos":
                    return self.builder.fsub(izquierda, derecha)
                elif operador == "multiplicado":
                    return self.builder.fmul(izquierda, derecha)
                elif operador in ("dividido", "/"):
                    return self.builder.fdiv(izquierda, derecha)
            else:

                # Operaciones aritmeticas (nombres exactos de CheLexer)
                if operador == "mas":
                    return self.builder.add(izquierda, derecha)
                elif operador == "menos":
                    return self.builder.sub(izquierda, derecha)
                elif operador == "multiplicado":
                    return self.builder.mul(izquierda, derecha)
                elif operador in ("dividido", "/"):
                    return self.builder.sdiv(izquierda, derecha)

            # Comparaciones (nombres exactos de CheLexer)
            mapa_cmp = {
                "menor": "<",
                "mayor": ">",
                "menor igual": "<=", "<=": "<=",
                "mayor igual": ">=", ">=": ">=",
                "igual": "==", "==": "==",
                "distinto": "!=", "!=": "!="
            }
            if operador in mapa_cmp:
                simbolo = mapa_cmp[operador]

                if izquierda.type == self.i8.as_pointer():
                    resultado = self.builder.call(self.strcmp, [izquierda, derecha])
                    cero_i32 = ir.Constant(self.i32, 0)
                    if operador == "igual":
                        return self.builder.icmp_signed("==", resultado, cero_i32)
                    elif operador == "distinto":
                        return self.builder.icmp_signed("!=", resultado, cero_i32)
                    raise Exception(
                        f"Comparación '{operador}' no soportada entre cadenas"
                    )

                if es_flotante:
                    return self.builder.fcmp_ordered(simbolo, izquierda, derecha)
                else:
                    return self.builder.icmp_signed(simbolo, izquierda, derecha)
            else:
                raise Exception(f"Operador desconocido: {operador}")
        elif isinstance(nodo, Negativo):
            val = self.generar_expresion(nodo.valor)
            if val.type in (self.float, self.double):
                return self.builder.fneg(val)
            return self.builder.neg(val)
        elif isinstance(nodo, Invocacion):
            fn = self.funciones.get(nodo.nombre)
            if fn is None:
                raise Exception(f"Función no declarada: {nodo.nombre}")

            # Cada argumento se convierte al tipo del parametro correspondiente:
            # si la funcion espera flotante y le pasas 10 (i32), hay que promoverlo.
            tipos_params = fn.function_type.args
            args = []
            for i, argumento in enumerate(nodo.argumentos):
                valor = self.generar_expresion(argumento)
                if i < len(tipos_params):
                    valor = self._convertir_a_tipo(valor, tipos_params[i])
                args.append(valor)

            return self.builder.call(fn, args, name=f"llamada_{nodo.nombre}")
        raise Exception(f"Expresion no soportada: {type(nodo).__name__}")

    # =====================================
    # Asignacion
    # =====================================

    def generar_asignacion(self, nodo):
        entrada = self._buscar_variable(nodo.id)
        if entrada is None:
            raise Exception(f"Variable no declarada: {nodo.id}")

        valor = self.generar_expresion(nodo.valor)
        direccion, tipo_variable = entrada
        valor = self._convertir_a_tipo(valor, tipo_variable)
        self.builder.store(valor, direccion)

    # =====================================
    # Imprimir (printf)
    # =====================================

    def generar_imprimir(self, nodo):
        cero = ir.Constant(self.i32, 0)

        # Caso 1: Es una CADENA literal (ej: "hola")
        if isinstance(nodo.valor, str):
            texto = nodo.valor.strip('"') + "\0"
            self.contador_str += 1
            var_str = self._crear_constante_str(texto, f"str_{self.contador_str}")
            ptr_str = self.builder.gep(var_str, [cero, cero], inbounds=True)
            ptr_fmt = self.builder.gep(self.fmt_str, [cero, cero], inbounds=True)
            self.builder.call(self.printf, [ptr_fmt, ptr_str])

        # Caso 2: Es una expresion o variable
        else:
            valor = self.generar_expresion(nodo.valor)
            cero = ir.Constant(self.i32, 0)

            if valor.type == self.i8.as_pointer():
                ptr_fmt = self.builder.gep(self.fmt_str, [cero, cero], inbounds=True)
                self.builder.call(self.printf, [ptr_fmt, valor])
            elif valor.type in (self.float, self.double):
                if valor.type == self.float:
                    valor = self.builder.fpext(valor, self.double)
                ptr_fmt = self.builder.gep(self.fmt_float, [cero, cero], inbounds=True)
                self.builder.call(self.printf, [ptr_fmt, valor])
            else:
                if valor.type == self.i1:
                    valor = self.builder.zext(valor, self.i32)
                ptr_fmt = self.builder.gep(self.fmt_int, [cero, cero], inbounds=True)
                self.builder.call(self.printf, [ptr_fmt, valor])

    # =====================================
    # Generar instrucciones y bloques
    # =====================================

    def generar_instruccion(self, nodo):
        if isinstance(nodo, Declaracion):
            self.generar_declaracion(nodo)
        elif isinstance(nodo, Asignacion):
            self.generar_asignacion(nodo)
        elif isinstance(nodo, InstruccionSi):
            self.generar_si(nodo)
        elif isinstance(nodo, InstruccionMientras):
            self.generar_mientras(nodo)
        elif isinstance(nodo, Imprimir):
            self.generar_imprimir(nodo)
        elif isinstance(nodo, DeclaracionFuncion):
            self.generar_funcion(nodo)
        elif isinstance(nodo, Retorno):
            self.generar_retorno(nodo)
        elif isinstance(nodo, Invocacion):
            # Llamada usada como instruccion: se descarta el resultado.
            self.generar_expresion(nodo)
        else:
            raise Exception(f"Instruccion no soportada: {type(nodo).__name__}")

    def generar_bloque(self, instrucciones):
        for instruccion in instrucciones:
            if self.builder.block.is_terminated:
                break
            self.generar_instruccion(instruccion)

    # =====================================
    # Generar IF y WHILE
    # =====================================

    def generar_si(self, nodo):
        condicion = self.generar_expresion(nodo.condicion)

        bloque_true = self.funcion.append_basic_block("if_true")
        bloque_false = self.funcion.append_basic_block("if_false")
        bloque_end = self.funcion.append_basic_block("if_end")

        self.builder.cbranch(condicion, bloque_true, bloque_false)

        self.builder.position_at_end(bloque_true)
        self.generar_bloque(nodo.bloqueverdadero)
        if not self.builder.block.is_terminated:
            self.builder.branch(bloque_end)

        self.builder.position_at_end(bloque_false)
        if nodo.bloquefalso is not None:
            self.generar_bloque(nodo.bloquefalso)
        if not self.builder.block.is_terminated:
            self.builder.branch(bloque_end)

        self.builder.position_at_end(bloque_end)

    def generar_retorno(self, nodo):
        valor = self.generar_expresion(nodo.valor)
        tipo_ret = self.funcion.function_type.return_type
        valor = self._convertir_a_tipo(valor, tipo_ret)
        self.builder.ret(valor)
    def generar_mientras(self, nodo):
        bloque_condicion = self.funcion.append_basic_block("while_cond")
        bloque_cuerpo = self.funcion.append_basic_block("while_body")
        bloque_end = self.funcion.append_basic_block("while_end")

        self.builder.branch(bloque_condicion)

        self.builder.position_at_end(bloque_condicion)
        condicion = self.generar_expresion(nodo.condicion)
        self.builder.cbranch(condicion, bloque_cuerpo, bloque_end)

        self.builder.position_at_end(bloque_cuerpo)
        self.generar_bloque(nodo.cuerpo)
        if not self.builder.block.is_terminated:
            self.builder.branch(bloque_condicion)

        self.builder.position_at_end(bloque_end)

    def _valor_cero(self, tipo_llvm):
        if tipo_llvm == self.i8.as_pointer():
            return ir.Constant(tipo_llvm, None)  # puntero null
        if tipo_llvm in (self.float, self.double):
            return ir.Constant(tipo_llvm, 0.0)
        return ir.Constant(tipo_llvm, 0)

    def _inicial_global(self, tipo_llvm):
        # Una cadena global arranca apuntando a la cadena vacia, no a null,
        # asi imprimirla antes de asignarle algo no rompe.
        if tipo_llvm == self.i8.as_pointer():
            return self.str_vacia.bitcast(self.i8.as_pointer())
        return self._valor_cero(tipo_llvm)

    def generar_funcion(self, nodo):
        fn = self.funciones[nodo.nombre]

        # guardar contexto de main
        fn_ant, builder_ant, variables_ant = self.funcion, self.builder, self.variables
        en_funcion_ant = self.en_funcion

        self.funcion = fn
        self.variables = {}  # scope nuevo, como en el checker
        self.en_funcion = True
        entrada = fn.append_basic_block("entry")
        self.builder = ir.IRBuilder(entrada)

        for (tipo_param, nombre), arg in zip(nodo.parametros, fn.args):
            arg.name = nombre
            tipo_llvm = self._obtener_tipo_llvm(tipo_param)
            dir_param = self.builder.alloca(tipo_llvm, name=nombre)
            self.builder.store(arg, dir_param)
            self.variables[nombre] = (dir_param, tipo_llvm)

        self.generar_bloque(nodo.cuerpo)

        if not self.builder.block.is_terminated:
            self.builder.ret(self._valor_cero(self._obtener_tipo_llvm(nodo.tipo)))

        # restaurar contexto de main
        self.funcion, self.builder, self.variables = fn_ant, builder_ant, variables_ant
        self.en_funcion = en_funcion_ant

    # =====================================
    # Generar programa
    # =====================================
    #La fase previa
    def declarar_funcion_llvm(self, nodo):
        tipo_ret = self._obtener_tipo_llvm(nodo.tipo)
        tipos_params = [self._obtener_tipo_llvm(t) for t, _ in nodo.parametros]
        tipo_fn = ir.FunctionType(tipo_ret, tipos_params)
        fn = ir.Function(self.module, tipo_fn, name=nodo.nombre)
        self.funciones[nodo.nombre] = fn

    def declarar_globales_llvm(self, instrucciones):
        """Crea TODAS las variables de nivel superior antes de generar cuerpos,
        para que las funciones puedan leerlas/escribirlas sin importar el orden."""
        declaradas = []
        self._recolectar_declaraciones(instrucciones, declaradas)
        for tipo_str, nombre in declaradas:
            if nombre in self.globales:
                continue
            tipo_llvm = self._obtener_tipo_llvm(tipo_str)
            gv = ir.GlobalVariable(self.module, tipo_llvm, name=f"global_{nombre}")
            gv.initializer = self._inicial_global(tipo_llvm)
            self.globales[nombre] = (gv, tipo_llvm)

    def _recolectar_declaraciones(self, instrucciones, destino):
        for inst in instrucciones:
            if isinstance(inst, Declaracion) and not isinstance(inst, DeclaracionFuncion):
                for nombre in inst.lista_variables:
                    destino.append((inst.tipo, nombre))
            elif isinstance(inst, InstruccionSi):
                self._recolectar_declaraciones(inst.bloqueverdadero, destino)
                if inst.bloquefalso is not None:
                    self._recolectar_declaraciones(inst.bloquefalso, destino)
            elif isinstance(inst, InstruccionMientras):
                self._recolectar_declaraciones(inst.cuerpo, destino)

    def generar_programa(self, instrucciones):
        if not isinstance(instrucciones, list):
            instrucciones = [instrucciones]

        # Fase 1: prototipos de todas las funciones (permite llamadas hacia
        # adelante y recursion)
        for inst in instrucciones:
            if isinstance(inst, DeclaracionFuncion):
                self.declarar_funcion_llvm(inst)

        # Fase 2: todas las variables de nivel superior como globales del modulo
        self.declarar_globales_llvm(instrucciones)

        # Fase 3: cuerpos de las funciones (cada uno cambia y restaura contexto)
        for inst in instrucciones:
            if isinstance(inst, DeclaracionFuncion):
                self.generar_funcion(inst)

        # Fase 4: main, sin las declaraciones de funcion
        for inst in instrucciones:
            if not isinstance(inst, DeclaracionFuncion):
                if self.builder.block.is_terminated:
                    break
                self.generar_instruccion(inst)

        if not self.builder.block.is_terminated:
            self.builder.ret(ir.Constant(self.i32, 0))

        return self.module