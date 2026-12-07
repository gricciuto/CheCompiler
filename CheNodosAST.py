class Nodo:
    def imprimir(self):
        pass
    pass
#probar con agregar un nodo (negativos) para los numeros negativos
class Valor(Nodo):
    def __init__(self,valor, tipo, lineno=None):
        self.valor = valor
        self.tipo = tipo
        self.lineno = lineno
    def imprimir(self,prefijo):
        print(f"{prefijo}VALOR: ",self.valor)
class BinOp(Nodo):
    def __init__(self,valora, operador, valorb, lineno = None):
        self.valora = valora
        self.valorb = valorb
        self.operador = operador
        self.lineno = lineno
    def imprimir(self):
        print("OP BINARIA: ",self.valora, self.operador, self.valorb)
class InstruccionMientras (Nodo):
    def __init__(self,condicion,cuerpo,lineno = None):
        self.condicion = condicion
        self.cuerpo = cuerpo
        self.lineno = lineno

    def imprimir(self):
        print("MIENTRAS: ",self.condicion, "HACER: ", self.cuerpo)
class InstruccionSi (Nodo):
    def __init__(self,condicion,bloqueverdadero,bloquefalso,lineno = None):
        self.condicion = condicion
        self.bloqueverdadero = bloqueverdadero
        self.bloquefalso = bloquefalso
        self.lineno = lineno


    def imprimir(self):
        print("SI: ", self.condicion, "HACER: ", self.bloqueverdadero, "SINO: ", self.bloquefalso)
class Asignacion(Nodo):
    def __init__(self,id,valor,lineno = None):
        self.id = id
        self.valor = valor
        self.lineno = lineno
    def imprimir(self):
        print("ASIGNACION A: ", self.id, " EL VALOR: ", self.valor)
class Retorno(Nodo):
    def __init__(self, valor, lineno=None):
        self.valor = valor
        self.lineno = lineno
    def imprimir(self):
        print("RETORNO: ", self.valor)
class Invocacion(Nodo):
    def __init__(self,nombre,argumentos, lineno=None):
        self.nombre = nombre
        if isinstance(argumentos, list):
            self.argumentos = argumentos
        elif argumentos is None:
            self.argumentos = []
        else:
            self.argumentos = [argumentos]
        self.lineno = lineno
    @property
    def argumento(self):
        # compatibilidad: código viejo esperaba una sola expresión
        return self.argumentos[0] if self.argumentos else None
    def imprimir(self):
        print("INVOCO: ",self.nombre, "CON ARGUMENTOS: ", self.argumentos)
class Declaracion (Nodo):
    tipoDeclaracion = "Variable"
    def __init__(self,tipo, lista_variables,lineno = None):
        self.tipo = tipo

        self.lista_variables = lista_variables
        self.lineno = lineno
class DeclaracionFuncion(Nodo):
    tipoDeclaracion = "Funcion"
    def __init__(self, tipo, nombre, parametros, cuerpo, lineno=None):
        self.tipo = tipo
        self.nombre = nombre
        self.parametros = parametros
        self.cuerpo = cuerpo
        self.lineno = lineno

    def imprimir(self):
        print(f"FUNCION {self.nombre} -> {self.tipo} | PARAMS: {self.parametros}")
class Imprimir(Nodo):
    def __init__(self,valor, lineno = None):
        #deberiamos poder pasarle una variable tambien para que la imprima, o una expresion
        self.lineno = lineno
        self.valor = valor
    def imprimir(self):
        print("IMPRESION: ",self.valor)
class Variable(Nodo):
    def __init__(self, nombre, lineno):
        self.lineno = lineno
        self.nombre = nombre
    def imprimir(self):
        print("VARIABLE: ", self.nombre)
class Negativo(Nodo):
    def __init__(self,valor,lineno = None):
        self.valor = valor
        self.lineno = lineno
    def imprimir(self):
        print("NEGATIVO: ", self.valor)


class NodeVisitor:
    def visit(self, node):
        # Si recibe una lista de nodos (como el programa o un bloque de instrucciones)
        if isinstance(node, list):
            for item in node:
                self.visit(item)
        # Si recibe un nodo del AST, busca el método visit_NombreDeLaClase
        elif isinstance(node, Nodo):
            method_name = f"visit_{type(node).__name__}"
            visitor = getattr(self, method_name, self.generic_visit)
            return visitor(node)

    def generic_visit(self, node):
        raise Exception(f"No se definió el método visit_{type(node).__name__} en el Visitor")