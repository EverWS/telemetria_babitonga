"""Registro dos resultados OBSERVADOS durante a execução dos testes.

Cada teste grava aqui o que efetivamente aconteceu (contadores, campos
retornados etc.). O executor salva esse registro em evidencias/ para compor a
tabela "resultado observado" do relatório. O registro é preenchido somente
pelo código dos testes em execução — nunca manualmente.
"""

REGISTRO: dict[str, dict] = {}


def registrar(identificador: str, **observado) -> None:
    REGISTRO.setdefault(identificador, {}).update(observado)
