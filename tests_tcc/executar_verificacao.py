"""Executor da verificação controlada do decodificador Python (TCC — Sambaqui).

Uso (na raiz do repositório, com o ambiente virtual da verificação):
    tests_tcc\\.venv\\Scripts\\python.exe tests_tcc\\executar_verificacao.py

Gera em tests_tcc/evidencias/:
    ambiente.txt                      SO, Python, dependências (pip freeze) e commit
    suite_original_web_dash.txt       saída real da suíte original do web_dash
    suite_original_demais.txt         saída real das demais suítes Python do repositório
    testes_tp01_tp05.txt              saída real dos testes TP01–TP05
    verificacao_complementar.txt      saída real da verificação complementar (schema 3)
    resultados.json                   situação, mensagens e valores observados por teste
    tabela_resultados.md              tabela gerada a partir de resultados.json

Nenhum arquivo de produção é alterado. Nenhum dado é inventado: as tabelas são
geradas a partir do que os testes efetivamente registraram durante a execução.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import os
import pathlib
import platform
import re
import subprocess
import sys
import unittest

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = AQUI.parent
EVID = AQUI / "evidencias"
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(AQUI))

# Descrição dos casos (condição de entrada e resultado esperado, conforme o roteiro).
CASOS = {
    "TP01": ("Quadro sintético completo (SOF A5 5A, cabeçalho v1/tipo 0x01/seq 0x1234/len 240, payload schema 3 e CRC16 correto) entregue byte a byte.",
             "Mensagem aceita e disponibilizada para decodificação."),
    "TP02": ("Quadro inicialmente válido com 1 bit alterado no payload (e, em subcaso, no campo de sequência do cabeçalho), sem recalcular o CRC.",
             "Mensagem rejeitada por divergência de CRC."),
    "TP03": ("Cabeçalho com len = MAX_PAYLOAD + 1 (245), seguido de 247 bytes de conteúdo; subcaso: linha REV_B_FRAME com len diferente do conteúdo.",
             "Rejeição por incompatibilidade de comprimento, sem processar o conteúdo."),
    "TP04": ("100 primeiros bytes de um quadro válido, silêncio maior que o timeout configurado e, em seguida, um novo quadro válido completo.",
             "Descarte do quadro parcial e recuperação da sincronização."),
    "TP05": ("Payload schema 3 válido com NaN, +inf e -inf em campos elétricos, térmicos, GPS, IMU, SoC, motor e 5 V; também schema 1.",
             "Valores não finitos não apresentados como medições válidas (None/null), JSON sem NaN/Infinity."),
    "COMPLEMENTAR": ("Payload schema 3 completo com valores sintéticos em todos os blocos, pela cadeia quadro binário -> FrameDecoder -> decodificação e pela linha REV_B_FRAME.",
                     "Todos os campos recuperados nos offsets corretos."),
}


class Tee(io.TextIOBase):
    """Escreve simultaneamente no terminal e no arquivo de evidência."""

    def __init__(self, *destinos):
        self.destinos = destinos

    def write(self, texto):
        for destino in self.destinos:
            destino.write(texto)
        return len(texto)

    def flush(self):
        for destino in self.destinos:
            destino.flush()


class ResultadoRegistrado(unittest.TextTestResult):
    """Guarda a situação de cada teste com a mensagem de erro, quando houver."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.situacoes: dict[str, dict] = {}

    def _id(self, teste):
        nome = teste.id().split(".")[-1]
        if nome.startswith("test_tp0"):
            return nome[5:9].upper()
        return "COMPLEMENTAR" if "complementar" in nome else nome

    def addSuccess(self, teste):
        super().addSuccess(teste)
        self.situacoes[self._id(teste)] = {"teste": teste.id(), "situacao": "aprovado", "mensagem": ""}

    def addFailure(self, teste, erro):
        super().addFailure(teste, erro)
        self.situacoes[self._id(teste)] = {"teste": teste.id(), "situacao": "reprovado",
                                           "mensagem": self._exc_info_to_string(erro, teste)}

    def addError(self, teste, erro):
        super().addError(teste, erro)
        self.situacoes[self._id(teste)] = {"teste": teste.id(), "situacao": "reprovado (erro de execução)",
                                           "mensagem": self._exc_info_to_string(erro, teste)}

    def addSkip(self, teste, motivo):
        super().addSkip(teste, motivo)
        self.situacoes[self._id(teste)] = {"teste": teste.id(), "situacao": "não executado", "mensagem": motivo}


def cabecalho(titulo: str) -> str:
    agora = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    return f"{'=' * 78}\n{titulo}\nExecutado em: {agora}\nPython: {sys.executable}\n{'=' * 78}\n"


def rodar_comando(comando: list[str]) -> tuple[int, str]:
    processo = subprocess.run(comando, cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return processo.returncode, (processo.stdout or "") + (processo.stderr or "")


def git(*args) -> str:
    return rodar_comando(["git", *args])[1].strip()


def registrar_ambiente() -> None:
    _, freeze = rodar_comando([sys.executable, "-m", "pip", "freeze"])
    linhas = [
        cabecalho("AMBIENTE DA VERIFICAÇÃO"),
        f"Sistema operacional: {platform.platform()} ({platform.machine()})",
        f"Versão do Python: {sys.version}",
        f"Executável: {sys.executable}",
        f"Ambiente virtual: {'sim' if sys.prefix != sys.base_prefix else 'não'} (prefix={sys.prefix})",
        f"Raiz do repositório: {RAIZ}",
        f"Branch: {git('branch', '--show-current')}",
        f"Commit analisado (HEAD): {git('rev-parse', 'HEAD')}",
        f"Último commit: {git('log', '-1', '--format=%h %s (%ci)')}",
        "Estado do Git (git status --short):",
        git("status", "--short") or "(sem alterações)",
        "",
        "Variáveis de ambiente que alteram o decodificador:",
        f"  TELEMETRIA_FRAME_TIMEOUT_SECONDS={os.getenv('TELEMETRIA_FRAME_TIMEOUT_SECONDS', '(não definida -> padrão do código)')}",
        "",
        "Dependências instaladas no ambiente (pip freeze):",
        freeze.strip(),
    ]
    (EVID / "ambiente.txt").write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print("\n".join(linhas))


def contar_unittest(codigo: int, saida: str) -> dict:
    """Extrai da saída real do unittest o total executado e o desfecho da suíte.

    Lê a linha "Ran N tests" e o rodapé "OK"/"FAILED (failures=.., errors=..)".
    Nada é estimado: se a linha não existir, o total fica None (não zero).
    """
    executados = re.search(r"^Ran (\d+) tests?", saida, re.MULTILINE)
    falhas = re.search(r"failures=(\d+)", saida)
    erros = re.search(r"errors=(\d+)", saida)
    pulados = re.search(r"skipped=(\d+)", saida)
    total = int(executados.group(1)) if executados else None
    n_falhas = int(falhas.group(1)) if falhas else 0
    n_erros = int(erros.group(1)) if erros else 0
    nao_executados = int(pulados.group(1)) if pulados else 0
    aprovados = None if total is None else total - n_falhas - n_erros - nao_executados
    return {"codigo_saida": codigo, "executados": total, "aprovados": aprovados,
            "falhas": n_falhas, "erros": n_erros, "reprovados": n_falhas + n_erros,
            "pulados": nao_executados}


def rodar_suite_original() -> dict:
    retornos = {}
    comando = [sys.executable, "-m", "unittest", "discover", "-s", "web_dash/tests", "-v"]
    codigo, saida = rodar_comando(comando)
    texto = cabecalho("SUÍTE ORIGINAL — web_dash/tests") + f"Comando: {' '.join(comando)}\nCódigo de saída: {codigo}\n\n{saida}"
    (EVID / "suite_original_web_dash.txt").write_text(texto, encoding="utf-8")
    print(texto)
    retornos["web_dash"] = contar_unittest(codigo, saida)

    blocos = [cabecalho("SUÍTES ORIGINAIS — demais pastas (testes host-side de contrato)")]
    for pasta in ("Datalogger", "TransmiterLoRa", "ReceiverLoRa", "DashboardAntenna"):
        comando = [sys.executable, "-m", "unittest", "discover", "-s", f"{pasta}/tests", "-v"]
        codigo, saida = rodar_comando(comando)
        retornos[pasta] = contar_unittest(codigo, saida)
        blocos.append(f"--- {pasta} ---\nComando: {' '.join(comando)}\nCódigo de saída: {codigo}\n{saida}\n")
    texto = "\n".join(blocos)
    (EVID / "suite_original_demais.txt").write_text(texto, encoding="utf-8")
    print(texto)
    return retornos


def rodar_modulo(modulo: str, arquivo: str, titulo: str) -> dict:
    with open(EVID / arquivo, "w", encoding="utf-8") as destino:
        saida = Tee(sys.stdout, destino)
        saida.write(cabecalho(titulo))
        try:
            suite = unittest.defaultTestLoader.loadTestsFromName(modulo)
        except Exception as exc:  # módulo não carregou: testes bloqueados
            saida.write(f"BLOQUEADO: não foi possível carregar {modulo}: {exc!r}\n")
            return {"_bloqueio": repr(exc)}
        runner = unittest.TextTestRunner(stream=saida, verbosity=2, resultclass=ResultadoRegistrado)
        resultado = runner.run(suite)
        saida.write(f"\nTotal executado: {resultado.testsRun} | falhas: {len(resultado.failures)} | "
                    f"erros: {len(resultado.errors)} | pulados: {len(resultado.skipped)}\n")
        return resultado.situacoes


def main() -> int:
    EVID.mkdir(parents=True, exist_ok=True)
    registrar_ambiente()
    retornos = rodar_suite_original()

    import observacoes  # registro preenchido pelos próprios testes durante a execução

    situacoes = {}
    situacoes.update(rodar_modulo("test_tp01_tp05", "testes_tp01_tp05.txt", "TESTES OBRIGATÓRIOS TP01–TP05"))
    situacoes.update(rodar_modulo("test_complementar_schema3", "verificacao_complementar.txt",
                                  "VERIFICAÇÃO COMPLEMENTAR — payload completo schema 3"))

    resultados = {
        "gerado_em": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "commit": git("rev-parse", "HEAD"),
        "suites_originais_codigo_saida": retornos,
        "casos": {},
    }
    for caso, (entrada, esperado) in CASOS.items():
        situacao = situacoes.get(caso, {"situacao": "não executado", "mensagem": "teste não encontrado na execução"})
        resultados["casos"][caso] = {
            "condicao_de_entrada": entrada,
            "resultado_esperado": esperado,
            "situacao": situacao["situacao"],
            "mensagem": situacao.get("mensagem", ""),
            "teste": situacao.get("teste", ""),
            "observado": observacoes.REGISTRO.get(caso, {}),
        }
    (EVID / "resultados.json").write_text(json.dumps(resultados, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    linhas = ["| Caso | Condição de entrada | Resultado esperado | Resultado observado | Situação |", "|---|---|---|---|---|"]
    for caso, dados in resultados["casos"].items():
        observado = "; ".join(f"{k}={v}" for k, v in dados["observado"].items()) or dados["mensagem"]
        linhas.append(f"| {caso} | {dados['condicao_de_entrada']} | {dados['resultado_esperado']} | {observado} | {dados['situacao']} |")
    (EVID / "tabela_resultados.md").write_text("\n".join(linhas) + "\n", encoding="utf-8")

    # Resumo geral: suítes originais e casos do TCC contados separadamente e somados.
    # Todos os números vêm da execução (saída do unittest e situação registrada por caso).
    def conta_casos(nomes):
        sel = [resultados["casos"][n] for n in nomes]
        return {
            "executados": sum(1 for d in sel if d["situacao"] != "não executado"),
            "aprovados": sum(1 for d in sel if d["situacao"] == "aprovado"),
            "falhas": sum(1 for d in sel if d["situacao"] == "reprovado"),
            "erros": sum(1 for d in sel if d["situacao"] == "reprovado (erro de execução)"),
            "nao_executados": sum(1 for d in sel if d["situacao"] == "não executado"),
        }

    tp = conta_casos(["TP01", "TP02", "TP03", "TP04", "TP05"])
    comp = conta_casos(["COMPLEMENTAR"])
    tcc = {k: tp[k] + comp[k] for k in tp}
    orig = {k: sum(r[k] or 0 for r in retornos.values()) for k in ("executados", "aprovados", "falhas", "erros", "pulados")}
    sem_contagem = [nome for nome, r in retornos.items() if r["executados"] is None]
    geral = {
        "executados": orig["executados"] + tcc["executados"],
        "aprovados": orig["aprovados"] + tcc["aprovados"],
        "falhas": orig["falhas"] + tcc["falhas"],
        "erros": orig["erros"] + tcc["erros"],
        "nao_executados": orig["pulados"] + tcc["nao_executados"],
    }
    aprovado_final = (not sem_contagem and geral["executados"] == geral["aprovados"]
                      and geral["nao_executados"] == 0
                      and all(r["codigo_saida"] == 0 for r in retornos.values()))

    def aprov(n):  # "1 aprovado" / "16 aprovados"
        return f"{n:>3} aprovado" + ("" if n == 1 else "s")

    def extras(c):  # só aparece quando houver algo além de aprovações
        partes = [f"{c[k]} {r}" for k, r in (("falhas", "falha(s)"), ("erros", "erro(s)"),
                                             ("pulados", "pulado(s)"), ("nao_executados", "não executado(s)")) if c.get(k)]
        return f"  ({', '.join(partes)})" if partes else ""

    sep = "=" * 60
    linhas_resumo = ["", sep, "RESUMO GERAL DA VERIFICAÇÃO — TCC SAMBAQUI", sep, "", "SUÍTES ORIGINAIS:"]
    for nome, r in retornos.items():
        valor = "contagem não encontrada" if r["executados"] is None else aprov(r["aprovados"]) + extras(r)
        linhas_resumo.append(f"  {nome + ':':<18}{valor}")
    linhas_resumo += [
        f"  {'Subtotal:':<18}{aprov(orig['aprovados'])}{extras(orig)}",
        "",
        "VERIFICAÇÃO CONTROLADA DO TCC:",
        f"  {'TP01–TP05:':<18}{aprov(tp['aprovados'])}{extras(tp)}",
        f"  {'Complementar:':<18}{aprov(comp['aprovados'])}{extras(comp)}",
        f"  {'Subtotal:':<18}{aprov(tcc['aprovados'])}{extras(tcc)}",
        "",
        "RESULTADO GERAL:",
        f"  Testes executados: {geral['executados']:>2}",
        f"  Testes aprovados:  {geral['aprovados']:>2}",
        f"  Falhas:            {geral['falhas']:>2}",
        f"  Erros:             {geral['erros']:>2}",
    ]
    if geral["nao_executados"]:
        linhas_resumo.append(f"  Não executados:    {geral['nao_executados']:>2}")
    if sem_contagem:
        linhas_resumo.append(f"  ATENÇÃO: contagem não encontrada na saída de {', '.join(sem_contagem)}")
    linhas_resumo += ["", f"RESULTADO FINAL: {'APROVADO' if aprovado_final else 'REPROVADO'}", sep]
    print("\n".join(linhas_resumo))

    resultados["resumo"] = {
        "suites_originais": orig,
        "tp01_tp05": tp,
        "complementar": comp,
        "casos_tcc": tcc,
        "total_geral": geral,
        "resultado_final": "APROVADO" if aprovado_final else "REPROVADO",
    }
    (EVID / "resultados.json").write_text(json.dumps(resultados, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    (EVID / "resumo.txt").write_text("\n".join(linhas_resumo).lstrip() + "\n", encoding="utf-8")

    return 0 if aprovado_final else 1


if __name__ == "__main__":
    sys.exit(main())
