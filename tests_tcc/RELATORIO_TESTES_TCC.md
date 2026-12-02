# Relatório de verificação controlada do decodificador Python — Projeto Sambaqui

Embarcação solar Sambaqui · Equipe Barco Solar Babitonga · Sistema de Telemetria

> Todos os valores de entrada usados nesta verificação são **dados sintéticos de
> teste**, gerados por `tests_tcc/construtores.py`. Nenhum deles é medição real
> da embarcação. Os resultados abaixo foram copiados das evidências geradas na
> execução de 2026-12-01 (pasta `tests_tcc/evidencias/`). Este relatório não
> inclui capturas de tela: as evidências são as saídas de terminal gravadas em
> arquivo `.txt` pelo próprio executor.

## 9.1 Objetivo

O objetivo foi verificar, em ambiente controlado e sem hardware, o comportamento
do decodificador de telemetria implementado em `web_dash/webserver.py`. Foram
verificados os seguintes componentes:

- **`FrameDecoder`:** a máquina de estados que remonta quadros recebidos byte a byte.
- **`crc16_ccitt()`:** o cálculo do CRC-16/CCITT-FALSE.
- **`decode_telemetry_payload()`:** a interpretação do payload de telemetria.

A verificação cobriu cinco critérios:

- aceitação de quadro íntegro (TP01);
- rejeição por CRC divergente (TP02);
- rejeição por comprimento inválido (TP03);
- descarte de quadro incompleto por tempo-limite, com recuperação do sincronismo (TP04);
- tratamento de valores não finitos (TP05).

De forma separada, uma verificação complementar conferiu a decodificação
completa do payload mais recente (schema 3).

## 9.2 Ambiente experimental

Fonte: `evidencias/ambiente.txt`.

| Item | Valor |
|---|---|
| Repositório | `C:\Projetos\telemetria` (raiz confirmada) |
| Branch | `feat/rev-b-spec-driven-telemetria` |
| Commit analisado | `1e3b0eb36cf4d4dc12e62992680dd35598ba454a` |
| Estado do Git | árvore limpa; única entrada não rastreada: `tests_tcc/` (criada nesta verificação) |
| Sistema operacional | Windows 11 Pro, build 26300, AMD64 (o Python o reporta como `Windows-10-10.0.26300-SP0`) |
| Python | 3.11.9 (MSC v.1938, 64 bits) |
| Ambiente | ambiente virtual isolado `tests_tcc/.venv` (o ambiente global não foi alterado) |
| Dependências diretas | `flask==3.1.3`, `flask-socketio==5.6.1`, `pyserial==3.5` (`tests_tcc/requirements-verificacao.txt`); lista completa via `pip freeze` em `ambiente.txt` |
| Framework de teste | `unittest` (biblioteca padrão; o repositório não usa pytest) |
| `TELEMETRIA_FRAME_TIMEOUT_SECONDS` | não definida, portanto valeu o padrão do código: 1,5 s |

Sobre as dependências e o uso de substitutos:

- **Sem substitutos:** nenhuma dependência foi trocada por simulação.
- **Porta serial:** não foi aberta. Os bytes foram entregues diretamente a
  `FrameDecoder.feed()`, com relógio controlado pelo teste (parâmetro `now`).
  Essa é a única condição de estímulo artificial. O tempo de silêncio do TP04,
  por exemplo, é simulado e não decorrido em tempo real.

## 9.3 Procedimentos

1. **Registro do ambiente.** Foram registrados o ambiente, o commit e o estado
   do Git antes de qualquer execução.
2. **Suíte original.** Os testes automatizados existentes no repositório foram
   executados sem nenhuma modificação:
   - `web_dash/tests` (16 testes);
   - por completude, as suítes host-side de contrato de `Datalogger`,
     `TransmiterLoRa`, `ReceiverLoRa` e `DashboardAntenna`.
3. **Mensagens sintéticas.** As mensagens foram construídas em
   `tests_tcc/construtores.py`:
   - formato do quadro: `A5 5A | versão | tipo | seq16 | len16 | payload | CRC16`,
     em little-endian;
   - o CRC é recalculado por uma implementação **independente** da função de
     produção, para que o teste não dependa do código verificado;
   - antes do TP01, ambas as implementações foram conferidas contra o vetor
     padrão `"123456789"`, cujo resultado esperado é `0x29B1`.
4. **TP01–TP05.** Os testes estão em `tests_tcc/test_tp01_tp05.py`:
   - cada um tem asserções explícitas sobre os contadores do decodificador
     (`crc_errors`, `framing_errors`), sobre os quadros devolvidos e sobre os
     campos decodificados;
   - cada teste grava o que observou em `observacoes.REGISTRO`.
5. **Verificação complementar.** Está em
   `tests_tcc/test_complementar_schema3.py` e foi executada separadamente.
6. **Execução orquestrada.** Tudo foi executado por
   `tests_tcc/executar_verificacao.py` com o Python do ambiente virtual.
   O executor:
   - grava a saída real de cada etapa em `evidencias/`;
   - gera `resultados.json` e `tabela_resultados.md` a partir do que os
     testes registraram.
7. **Arquivos de produção intocados.** Nenhum arquivo de produção, de firmware
   ou do dashboard foi alterado.

Comando para reproduzir, na raiz do repositório:

```powershell
tests_tcc\.venv\Scripts\python.exe tests_tcc\executar_verificacao.py
```

## 9.4 Resultados

### Suítes originais (antes dos novos testes)

Fontes: `evidencias/suite_original_web_dash.txt` e `evidencias/suite_original_demais.txt`.

| Suíte | Testes | Resultado | Código de saída |
|---|---|---|---|
| `web_dash/tests` | 16 | OK | 0 |
| `Datalogger/tests` | 16 | OK | 0 |
| `TransmiterLoRa/tests` | 4 | OK | 0 |
| `ReceiverLoRa/tests` | 7 | OK | 0 |
| `DashboardAntenna/tests` | 5 | OK | 0 |

### Casos de teste

Fontes: `evidencias/testes_tp01_tp05.txt`, `evidencias/verificacao_complementar.txt`
e `evidencias/resultados.json`. Nenhum teste reportou mensagem de erro.

| Caso | Condição de entrada | Resultado esperado | Resultado observado | Situação |
|---|---|---|---|---|
| TP01 | Quadro sintético de 250 B (tipo 0x01, seq 0x1234, len 240, payload schema 3, CRC correto) entregue byte a byte | Mensagem aceita e disponibilizada para decodificação | 1 quadro reconhecido; tipo 1, seq 0x1234; payload idêntico ao enviado; `crc_errors=0`, `framing_errors=0`; decodificado como schema 3; CRC de `"123456789"` = 0x29B1 | Aprovado |
| TP02 | Mesmo quadro com 1 bit invertido no byte 28 do payload (0x00 → 0x01), CRC não recalculado; subcaso com bit invertido no campo de sequência | Rejeição por divergência de CRC | 0 quadros aceitos e `crc_errors=1` no caso do payload; 0 quadros aceitos e `crc_errors=1` no subcaso do cabeçalho | Aprovado |
| TP03 | Cabeçalho com `len=245` (MAX_PAYLOAD+1) seguido de 247 bytes; subcaso com linha `REV_B_FRAME` com `len=10` e 9 bytes | Rejeição por incompatibilidade de comprimento, sem processar o conteúdo | `framing_errors=1` logo após o cabeçalho; 0 quadros; `crc_errors=0` (o conteúdo não foi processado); o quadro válido seguinte (seq 4) foi aceito; um quadro de exatamente 244 B foi aceito; a linha divergente foi rejeitada (`None`) | Aprovado |
| TP04 | 100 bytes iniciais de um quadro (seq 10), silêncio simulado de 1,6 s (timeout 1,5 s) e depois um quadro completo (seq 11) | Descarte do quadro parcial e recuperação do sincronismo | Quadros recuperados: `[11]`; `framing_errors=1` (descarte por timeout); `crc_errors=0`. No caso de controle sem silêncio: 0 quadros e `crc_errors=1` | Aprovado |
| TP05 | Payload schema 3 com NaN, +∞ e −∞ em 17 campos (elétricos, térmicos, GPS, IMU, SoC, motor e 5 V), além de um payload schema 1 com potência NaN | Valores não finitos não apresentados como medições válidas | 17 de 17 campos convertidos em `None` e nenhum em zero; vizinhos finitos preservados; `json.dumps(allow_nan=False)` sem erro, com 0 ocorrências de NaN/Infinity; nenhum ponto de trilha gerado; potência do schema 1 = `None` | Aprovado |
| Complementar | Payload schema 3 completo (240 B) com valores sintéticos em todos os blocos, percorrido pelo quadro binário e pela linha `REV_B_FRAME` (RSSI −94 dBm, SNR 6,5 dB) | Todos os campos recuperados nos offsets corretos | Ver o detalhamento abaixo | Aprovado |

Detalhamento da verificação complementar:

- **Esquema e caminhos:** decodificado como schema 3, com payload de 240 B,
  pelos dois caminhos (quadro binário e linha `REV_B_FRAME`).
- **Blocos conferidos campo a campo:**
  - elétrico, com 4 canais (MPPT A, B, C e bateria);
  - térmico, com 10 sensores;
  - inercial, com acelerações nos três eixos, pitch e roll;
  - navegação (GPS);
  - SoC, motor, alimentação de 5 V e flags.
- **Estado do dashboard:** RSSI/SNR propagados ao snapshot e ponto de trilha gerado.

Resumo:

- 6 casos executados: **6 aprovados, 0 reprovados, 0 bloqueados, 0 não executados**.
- As 5 suítes originais também passaram, totalizando 48 testes.

## 9.5 Discussão

**TP01 e TP02 (integridade).** Os dois casos mostram que o decodificador só
disponibiliza um quadro quando o CRC-16/CCITT-FALSE confere.

- Basta a inversão de um único bit, no payload ou no cabeçalho, para a mensagem
  ser descartada e o contador `crc_errors` ser incrementado.
- A conferência do CRC foi feita contra uma implementação de referência
  independente, validada pelo vetor padrão `0x29B1`. Assim, o resultado não é
  circular, ou seja, não depende do próprio código verificado.

**TP03 (validação de comprimento).** A rejeição ocorre já no cabeçalho, antes
da leitura do conteúdo. Três evidências sustentam isso:

- `framing_errors=1` logo após o cabeçalho;
- `crc_errors=0` depois dos 247 bytes seguintes;
- aceitação do quadro válido que vem em seguida.

Isso limita o consumo de memória a `MAX_PAYLOAD` (244 B). O limite exato de
244 B continua aceito. O caminho textual (`parse_receiver_line`) também rejeita
inconsistências entre o campo `len` e o conteúdo.

**TP04 (tempo-limite).** O caso de controle mostra a importância do mecanismo.

- Sem o silêncio, os bytes do novo quadro são absorvidos pelo quadro incompleto
  anterior, e o resultado é um falso erro de CRC com perda do quadro válido.
- Com o tempo-limite de 1,5 s excedido, o estado parcial é descartado e o quadro
  seguinte é recuperado integralmente.

O valor do tempo-limite pode ser alterado pela variável de ambiente
`TELEMETRIA_FRAME_TIMEOUT_SECONDS`. Nesta verificação ela não estava definida.

**TP05 (valores não finitos).** NaN e ±∞ nunca são apresentados como zero nem
como número: são convertidos em `None`, que vira `null` no JSON. Com isso:

- o JSON enviado ao navegador é estrito (`allow_nan=False`);
- coordenadas GPS não finitas não geram ponto de trilha no mapa.

Há uma observação de comportamento que não reprova o teste. O campo `gps.valid`
continua refletindo o byte informado no payload (`true`) mesmo quando latitude e
longitude chegam como `None`. A proteção ocorre na camada `DashboardState`, que
ignora o ponto. O decodificador não cruza esses campos com `valid_flags`.

**Verificação complementar.** Ela confirma que todos os blocos do schema 3
(elétrico, térmico, inercial e de navegação, além de SoC, motor, 5 V e flags)
são lidos nos offsets esperados, tanto pelo caminho binário quanto pelo caminho
textual do receptor.

## 9.6 Limitações

- **Escopo do software:** os testes verificam somente o software Python do
  decodificador, executado em um computador de mesa. Eles **não** comprovam:
  - o enlace LoRa (alcance, perda de pacotes, RSSI/SNR reais, tempo no ar);
  - a exatidão ou a calibração dos sensores;
  - o desempenho, a temporização ou o consumo dos firmwares embarcados (RP2040,
    Heltec e ESP32-C3).
- **Dados sintéticos:** os dados são sintéticos. Nenhum quadro foi capturado de
  hardware real, e os valores de RSSI/SNR usados na linha do receptor são
  fictícios.
- **Estímulo sem porta serial:** a porta serial não foi aberta. Os bytes foram
  injetados diretamente no decodificador com relógio simulado, então o tempo de
  silêncio do TP04 não foi decorrido em tempo real. Ficaram fora da verificação:
  - o comportamento do `pyserial`;
  - os *buffers* do sistema operacional;
  - a latência do Socket.IO.
- **Ruído realista não testado:** os erros injetados são pontuais (um bit, um
  comprimento ou um corte). Rajadas de ruído, SOF espúrio no meio do fluxo e
  sequências longas com perdas não foram exploradas estatisticamente.
- **Suítes de firmware:** as suítes de contrato dos firmwares (`Datalogger`,
  `TransmiterLoRa`, `ReceiverLoRa` e `DashboardAntenna`) inspecionam o
  código-fonte. Elas não substituem compilação nem ensaio de bancada/HIL.

## 9.7 Texto acadêmico

**Seção 4.3 — Verificação do decodificador de telemetria.**

A verificação do decodificador de telemetria implementado em Python foi
conduzida em ambiente controlado, sem hardware, com Python 3.11.9 em ambiente
virtual isolado no Windows 11. O código analisado corresponde ao commit
`1e3b0eb` do repositório do projeto. Inicialmente, executou-se a suíte de testes
automatizados preexistente, que obteve aprovação integral: 16 testes do módulo
web e 32 testes de contrato dos firmwares. Em seguida, foram construídas
mensagens sintéticas no formato de quadro definido pelo sistema, com o CRC-16
calculado por implementação independente e previamente conferida pelo vetor
padrão `0x29B1`. Essas mensagens foram aplicadas a cinco casos de teste: quadro
válido (TP01), CRC divergente (TP02), comprimento acima do limite de 244 bytes
(TP03), quadro incompleto seguido de tempo-limite (TP04) e valores não finitos
no payload (TP05). Os cinco casos foram aprovados por asserções automáticas. O
quadro íntegro foi aceito sem incremento dos contadores de erro. A alteração de
um único bit causou a rejeição da mensagem por CRC. O comprimento inválido foi
recusado ainda no cabeçalho, sem processamento do conteúdo. O quadro parcial foi
descartado após o tempo-limite de 1,5 s, com recuperação do quadro seguinte.

**Seção 4.5 — Discussão dos resultados da verificação.**

Os resultados indicam que o decodificador atende aos requisitos de integridade e
robustez estabelecidos para a recepção da telemetria em solo. Somente mensagens
com CRC válido e comprimento compatível são disponibilizadas, e falhas de
enquadramento não impedem a ressincronização com os quadros subsequentes. Na
verificação de valores não finitos, os 17 campos preenchidos com NaN ou infinito
foram apresentados como ausentes, e nenhum deles foi convertido em zero. O
documento JSON gerado permaneceu válido em modo estrito. Uma verificação
complementar confirmou a decodificação correta de todos os blocos do formato de
payload mais recente (schema 3, 240 bytes), abrangendo grandezas elétricas,
térmicas, inerciais e de navegação, por ambos os caminhos de entrada do
servidor. Ressalta-se, contudo, que tais resultados se restringem ao componente
de software verificado com dados sintéticos. Eles não constituem evidência do
desempenho do enlace LoRa, da exatidão dos sensores nem do comportamento
temporal dos firmwares embarcados, aspectos que demandam ensaios de bancada e
em campo.

## Arquivos desta verificação

| Arquivo | Conteúdo |
|---|---|
| `tests_tcc/construtores.py` | construtores de quadros e payloads sintéticos, com CRC de referência |
| `tests_tcc/observacoes.py` | registro dos valores observados durante a execução |
| `tests_tcc/test_tp01_tp05.py` | casos TP01–TP05 |
| `tests_tcc/test_complementar_schema3.py` | verificação complementar do schema 3 |
| `tests_tcc/executar_verificacao.py` | executor que gera as evidências |
| `tests_tcc/requirements-verificacao.txt` | dependências do ambiente virtual |
| `tests_tcc/evidencias/ambiente.txt` | SO, Python, commit, estado do Git e `pip freeze` |
| `tests_tcc/evidencias/suite_original_web_dash.txt` | saída da suíte original do `web_dash` |
| `tests_tcc/evidencias/suite_original_demais.txt` | saída das suítes dos firmwares |
| `tests_tcc/evidencias/testes_tp01_tp05.txt` | saída dos testes TP01–TP05 |
| `tests_tcc/evidencias/verificacao_complementar.txt` | saída da verificação complementar |
| `tests_tcc/evidencias/resultados.json` | situação, mensagem e valores observados por caso |
| `tests_tcc/evidencias/tabela_resultados.md` | tabela gerada automaticamente de `resultados.json` |
| `tests_tcc/evidencias/resumo.txt` | resumo da execução: contagem por suíte original (lida da linha `Ran N tests`), casos do TCC e total geral (54 executados, 54 aprovados) |
