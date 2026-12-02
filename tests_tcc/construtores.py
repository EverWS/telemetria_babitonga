"""Construtores de mensagens SINTÉTICAS para a verificação controlada do decodificador.

ATENÇÃO: todos os valores gerados aqui são DADOS DE TESTE artificiais. Eles não
representam medições reais da embarcação Sambaqui.

O formato segue o que está implementado em ``web_dash/webserver.py`` (e na spec
docs/specs/TELEMETRY_FRAME.md do repositório local):

    SOF[2]=A5 5A | version[1] | type[1] | seq16[2] | len16[2] | payload[len] | CRC16[2]

Campos numéricos em little-endian; CRC16-CCITT-FALSE (polinômio 0x1021, valor
inicial 0xFFFF) calculado de ``version`` até o último byte do payload.

O CRC é recalculado aqui de forma INDEPENDENTE (não reutiliza a função do
código de produção) para que o teste não dependa da própria implementação
que está sendo verificada.
"""

from __future__ import annotations

import math
import struct

SOF = b"\xA5\x5A"
VERSAO_QUADRO = 1
TIPO_TELEMETRIA = 0x01


def crc16_referencia(dados: bytes) -> int:
    """CRC-16/CCITT-FALSE de referência (implementação independente)."""
    crc = 0xFFFF
    for byte in dados:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def montar_cabecalho(tipo: int, sequencia: int, comprimento: int, versao: int = VERSAO_QUADRO) -> bytes:
    """Cabeçalho de 6 bytes: versão, tipo, sequência (u16) e comprimento (u16)."""
    return struct.pack("<BBHH", versao, tipo, sequencia & 0xFFFF, comprimento)


def montar_quadro(tipo: int, sequencia: int, payload: bytes, versao: int = VERSAO_QUADRO) -> bytes:
    """Quadro completo e correto: SOF + cabeçalho + payload + CRC16 (little-endian)."""
    corpo = montar_cabecalho(tipo, sequencia, len(payload), versao) + payload
    return SOF + corpo + struct.pack("<H", crc16_referencia(corpo))


def payload_schema3(
    *,
    canais=None,
    temperaturas=None,
    qtd_temperaturas: int = 3,
    gps=(1, 1, 9, -26.25, -48.65, 0.9, 6.4, 123.0),
    imu=(1, 0.02, -0.01, 0.98, 1.5, -2.0),
    soc=(78.5, 9.2, 1),
    motor=(1, 0, 120, 1500.0, 45.0, 38.0, 21.0, 50.4, 42.0),
    alimentacao_5v: float = 5.02,
    flags_erro: int = 0,
    timestamp_ms: int = 5678,
) -> bytes:
    """Payload schema 3 (240 bytes) com valores SINTÉTICOS de teste.

    Layout (offsets) conforme a tabela da spec e o ``_decode_schema_3``:
      0  cabeçalho (schema, canais, qtd. temperaturas, reservado, timestamp)
      8  4 canais x 24 B (V, I, P, Wh, fluxo, valid_flags) — MPPT A, B, C, BATERIA
      104 10 temperaturas (float32)
      144 GPS (valid, fix, satélites, reservado, lat, lon, hdop, velocidade, rumo)
      168 IMU (valid, 3 reservados, ax, ay, az, pitch, roll)
      192 SoC (soc_pct, ah_from_full, soc_source, 3 reservados)
      204 motor (valid, falha, idade_ms, rpm, temp, temp FET, corrente, tensão, duty)
      232 alimentação 5 V (float32)
      236 error_flags (u32)
    """
    if canais is None:
        canais = [
            (41.0, 10.0, 410.0, 1.0, 4.0, 0x10F),  # MPPT A (dados de teste)
            (42.0, 11.0, 462.0, 2.0, 5.0, 0x10F),  # MPPT B (dados de teste)
            (43.0, 12.0, 516.0, 3.0, math.nan, 0x00F),  # MPPT C (dados de teste)
            (50.5, 20.0, 1010.0, -4.0, math.nan, 0x00F),  # BATERIA (dados de teste)
        ]
    if temperaturas is None:
        temperaturas = [20.0, 21.0, 22.0] + [math.nan] * 7
    dados = bytearray(struct.pack("<BBBBI", 3, 4, qtd_temperaturas, 0, timestamp_ms))
    for canal in canais:
        dados += struct.pack("<5fI", *canal)
    dados += struct.pack("<10f", *temperaturas)
    dados += struct.pack("<BBBB5f", *gps[:3], 0, *gps[3:])
    dados += struct.pack("<B3x5f", *imu)
    dados += struct.pack("<ffB3x", *soc)
    dados += struct.pack("<BBH6f", *motor)
    dados += struct.pack("<fI", alimentacao_5v, flags_erro)
    if len(dados) != 240:
        raise AssertionError(f"payload schema 3 deveria ter 240 bytes, tem {len(dados)}")
    return bytes(dados)


def alimentar(decodificador, dados: bytes, inicio: float = 0.0, intervalo: float = 0.001):
    """Entrega os bytes um a um ao ``FrameDecoder.feed`` com relógio controlado.

    Retorna (lista de quadros devolvidos, instante do último byte).
    """
    quadros = []
    agora = inicio
    for indice, byte in enumerate(dados):
        agora = inicio + indice * intervalo
        quadro = decodificador.feed(byte, now=agora)
        if quadro is not None:
            quadros.append(quadro)
    return quadros, agora
