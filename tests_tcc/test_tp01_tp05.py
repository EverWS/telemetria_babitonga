"""Testes obrigatórios TP01–TP05 — verificação controlada do decodificador Python.

Objeto de teste (código de produção, NÃO modificado):
    web_dash/webserver.py — FrameDecoder, crc16_ccitt(), decode_telemetry_payload()

Todas as mensagens são SINTÉTICAS (ver construtores.py). Nenhum sensor, placa
RP2040/ESP32-C3 ou rádio LoRa é utilizado.
"""

from __future__ import annotations

import json
import math
import pathlib
import struct
import sys
import unittest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from web_dash import webserver  # noqa: E402  (código de produção sob teste)
from construtores import (  # noqa: E402
    SOF,
    TIPO_TELEMETRIA,
    alimentar,
    crc16_referencia,
    montar_cabecalho,
    montar_quadro,
    payload_schema3,
)
from observacoes import registrar  # noqa: E402


class TP01QuadroValido(unittest.TestCase):
    """TP01 — Identificação de quadro válido."""

    def test_tp01_quadro_valido_e_aceito(self):
        # Pré-condição: a CRC de produção coincide com a referência independente e
        # com o valor de verificação padrão do CRC-16/CCITT-FALSE ("123456789" -> 0x29B1).
        self.assertEqual(webserver.crc16_ccitt(b"123456789"), 0x29B1)
        self.assertEqual(crc16_referencia(b"123456789"), 0x29B1)

        payload = payload_schema3()  # 240 bytes, dados de teste
        quadro = montar_quadro(TIPO_TELEMETRIA, 0x1234, payload)
        decodificador = webserver.FrameDecoder()
        quadros, _ = alimentar(decodificador, quadro)

        self.assertEqual(len(quadros), 1, "exatamente um quadro deve ser reconhecido")
        recebido = quadros[0]
        self.assertEqual(recebido.frame_type, TIPO_TELEMETRIA)
        self.assertEqual(recebido.sequence, 0x1234)
        self.assertEqual(recebido.payload, payload)
        self.assertEqual(decodificador.crc_errors, 0)
        self.assertEqual(decodificador.framing_errors, 0)
        decodificado = webserver.decode_telemetry_payload(recebido.payload)
        self.assertIsNotNone(decodificado, "o payload aceito deve ser decodificável")
        self.assertEqual(decodificado["schema_version"], 3)

        registrar(
            "TP01",
            bytes_do_quadro=len(quadro),
            quadros_reconhecidos=len(quadros),
            tipo=recebido.frame_type,
            sequencia=hex(recebido.sequence),
            payload_identico=recebido.payload == payload,
            crc_errors=decodificador.crc_errors,
            framing_errors=decodificador.framing_errors,
            schema_decodificado=decodificado["schema_version"],
            crc_padrao_123456789=hex(webserver.crc16_ccitt(b"123456789")),
        )


class TP02CrcIncorreto(unittest.TestCase):
    """TP02 — Rejeição por CRC incorreto."""

    def _rejeita(self, quadro_alterado: bytes):
        decodificador = webserver.FrameDecoder()
        quadros, _ = alimentar(decodificador, quadro_alterado)
        return decodificador, quadros

    def test_tp02_byte_do_payload_alterado_e_rejeitado(self):
        payload = payload_schema3()
        quadro = bytearray(montar_quadro(TIPO_TELEMETRIA, 7, payload))
        indice = 8 + 20  # um byte no meio do payload (após SOF + cabeçalho)
        original = quadro[indice]
        quadro[indice] ^= 0x01  # altera 1 bit, sem recalcular o CRC
        decodificador, quadros = self._rejeita(bytes(quadro))

        self.assertEqual(quadros, [], "quadro com payload alterado não pode ser aceito")
        self.assertEqual(decodificador.crc_errors, 1)

        # Subcaso: alteração no cabeçalho (número de sequência), CRC mantido.
        quadro_cab = bytearray(montar_quadro(TIPO_TELEMETRIA, 7, payload))
        quadro_cab[4] ^= 0x01  # byte baixo da sequência
        decodificador_cab, quadros_cab = self._rejeita(bytes(quadro_cab))
        self.assertEqual(quadros_cab, [])
        self.assertEqual(decodificador_cab.crc_errors, 1)

        registrar(
            "TP02",
            posicao_alterada_payload=indice,
            byte_original=hex(original),
            byte_alterado=hex(original ^ 0x01),
            quadros_aceitos_payload=len(quadros),
            crc_errors_payload=decodificador.crc_errors,
            quadros_aceitos_cabecalho=len(quadros_cab),
            crc_errors_cabecalho=decodificador_cab.crc_errors,
        )


class TP03ComprimentoInvalido(unittest.TestCase):
    """TP03 — Comprimento inválido."""

    def test_tp03_comprimento_acima_do_limite_e_rejeitado(self):
        limite = webserver.MAX_PAYLOAD
        excedente = limite + 1
        cabecalho = SOF + montar_cabecalho(TIPO_TELEMETRIA, 3, excedente)
        decodificador = webserver.FrameDecoder()

        _, t = alimentar(decodificador, cabecalho)
        erros_apos_cabecalho = decodificador.framing_errors
        self.assertEqual(erros_apos_cabecalho, 1, "o cabeçalho deve ser recusado ao ler o comprimento")

        # "Conteúdo" que seria o payload + CRC: zeros (sem marcador SOF), para
        # verificar que nada disso é processado como quadro.
        conteudo = bytes(excedente + 2)
        quadros, t = alimentar(decodificador, conteudo, inicio=t + 0.001)
        self.assertEqual(quadros, [])
        self.assertEqual(decodificador.crc_errors, 0, "o conteúdo não pode chegar à verificação de CRC")

        # O decodificador continua utilizável: o próximo quadro válido é aceito.
        valido = montar_quadro(TIPO_TELEMETRIA, 4, b"teste")
        quadros_depois, _ = alimentar(decodificador, valido, inicio=t + 0.001)
        self.assertEqual([q.sequence for q in quadros_depois], [4])

        # Limite exato (MAX_PAYLOAD) continua aceito.
        no_limite = montar_quadro(TIPO_TELEMETRIA, 5, bytes(range(256))[:limite])
        quadros_limite, _ = alimentar(webserver.FrameDecoder(), no_limite)
        self.assertEqual(len(quadros_limite), 1)

        # Subcaso na linha de texto do ReceiverLoRa: len declarado != bytes enviados.
        linha = "REV_B_FRAME type=1 seq=9 len=10 rssi=-90 snr=7.00 lost=0 payload=" + "00" * 9
        self.assertIsNone(webserver.parse_receiver_line(linha))

        registrar(
            "TP03",
            max_payload=limite,
            comprimento_declarado=excedente,
            framing_errors_apos_cabecalho=erros_apos_cabecalho,
            quadros_aceitos=len(quadros),
            crc_errors=decodificador.crc_errors,
            proximo_quadro_valido_aceito=[q.sequence for q in quadros_depois],
            quadro_no_limite_aceito=len(quadros_limite) == 1,
            linha_receptor_len_divergente="rejeitada (None)",
        )


class TP04QuadroIncompletoETimeout(unittest.TestCase):
    """TP04 — Quadro incompleto e timeout."""

    def test_tp04_quadro_parcial_e_descartado_e_sincronismo_recuperado(self):
        timeout = webserver.FRAME_TIMEOUT_SECONDS
        parcial = montar_quadro(TIPO_TELEMETRIA, 10, payload_schema3())[:100]
        novo = montar_quadro(TIPO_TELEMETRIA, 11, payload_schema3(timestamp_ms=6000))
        # Pré-condição do caso de controle: o trecho final do novo quadro não
        # contém um marcador SOF que permita ressincronização acidental.
        self.assertNotIn(SOF, novo[150:])

        decodificador = webserver.FrameDecoder()
        quadros_parcial, t = alimentar(decodificador, parcial)
        self.assertEqual(quadros_parcial, [])
        inicio_novo = t + timeout + 0.1  # silêncio maior que o timeout configurado
        quadros, _ = alimentar(decodificador, novo, inicio=inicio_novo)

        self.assertEqual([q.sequence for q in quadros], [11], "o quadro novo deve ser recuperado")
        self.assertGreaterEqual(decodificador.framing_errors, 1, "o descarte do parcial deve ser contabilizado")
        self.assertEqual(decodificador.crc_errors, 0)

        # Controle: SEM o silêncio, o parcial absorve os bytes do novo quadro.
        controle = webserver.FrameDecoder()
        _, t2 = alimentar(controle, parcial)
        quadros_controle, _ = alimentar(controle, novo, inicio=t2 + 0.001)
        self.assertEqual(quadros_controle, [], "sem timeout o novo quadro é perdido (comportamento esperado)")

        registrar(
            "TP04",
            timeout_configurado_s=timeout,
            bytes_parciais_enviados=len(parcial),
            silencio_aplicado_s=round(timeout + 0.1, 3),
            quadros_recuperados=[q.sequence for q in quadros],
            framing_errors=decodificador.framing_errors,
            crc_errors=decodificador.crc_errors,
            controle_sem_silencio_quadros=len(quadros_controle),
            controle_sem_silencio_crc_errors=controle.crc_errors,
        )


class TP05ValoresNaoFinitos(unittest.TestCase):
    """TP05 — Tratamento de valores não finitos (NaN e infinito)."""

    def test_tp05_nan_e_infinito_viram_none_e_json_estrito(self):
        nan, inf = math.nan, math.inf
        payload = payload_schema3(
            canais=[
                (nan, inf, -inf, 1.0, 4.0, 0x10F),  # MPPT A com V=NaN, I=+inf, P=-inf
                (42.0, 11.0, 462.0, 2.0, 5.0, 0x10F),
                (43.0, 12.0, 516.0, 3.0, nan, 0x00F),
                (50.5, 20.0, 1010.0, -4.0, nan, 0x00F),
            ],
            temperaturas=[nan, inf, 22.0] + [nan] * 7,
            qtd_temperaturas=3,
            gps=(1, 1, 9, nan, inf, -inf, nan, inf),
            imu=(1, 0.0, 0.0, 1.0, nan, inf),
            soc=(nan, inf, 1),
            motor=(1, 0, 120, nan, inf, 38.0, 21.0, 50.4, 42.0),
            alimentacao_5v=-inf,
        )
        # Confirma que os valores não finitos estão de fato no payload binário.
        self.assertTrue(math.isnan(struct.unpack_from("<f", payload, 8)[0]))
        self.assertTrue(math.isinf(struct.unpack_from("<f", payload, 12)[0]))

        d = webserver.decode_telemetry_payload(payload)
        self.assertIsNotNone(d)
        mppt_a = d["channels"][0]
        nao_finitos = {
            "MPPT A tensão": mppt_a["voltage_v"],
            "MPPT A corrente": mppt_a["current_a"],
            "MPPT A potência": mppt_a["power_w"],
            "temperatura 1": d["temperatures"][0],
            "temperatura 2": d["temperatures"][1],
            "GPS latitude": d["gps"]["latitude"],
            "GPS longitude": d["gps"]["longitude"],
            "GPS HDOP": d["gps"]["hdop"],
            "GPS velocidade": d["gps"]["speed_kn"],
            "GPS rumo": d["gps"]["course_deg"],
            "IMU pitch": d["imu"]["pitch_deg"],
            "IMU roll": d["imu"]["roll_deg"],
            "SoC": d["battery_state"]["soc_pct"],
            "Ah desde cheio": d["battery_state"]["ah_from_full"],
            "motor RPM": d["motor"]["rpm"],
            "motor temperatura": d["motor"]["temperature_c"],
            "alimentação 5 V": d["supply_5v_v"],
        }
        for nome, valor in nao_finitos.items():
            self.assertIsNone(valor, f"{nome} deveria ser None (era não finito)")
            self.assertNotEqual(valor, 0, f"{nome} não pode virar zero")

        # Valores finitos vizinhos permanecem intactos.
        self.assertAlmostEqual(mppt_a["energy_wh"], 1.0, places=5)
        self.assertAlmostEqual(mppt_a["flow_l_min"], 4.0, places=5)
        self.assertAlmostEqual(d["temperatures"][2], 22.0, places=5)
        self.assertAlmostEqual(d["motor"]["fet_temperature_c"], 38.0, places=5)

        # Serialização JSON estrita: allow_nan=False falharia se houvesse NaN/Infinity.
        texto = json.dumps(d, allow_nan=False)
        for token in ("NaN", "Infinity"):
            self.assertNotIn(token, texto)

        # Na camada de estado do dashboard, posição não finita não vira ponto de trilha.
        estado = webserver.DashboardState()
        snapshot, ponto = estado.update(webserver.Frame(TIPO_TELEMETRIA, 1, payload))
        self.assertIsNotNone(snapshot)
        self.assertIsNone(ponto, "posição GPS não finita não pode entrar na trilha do mapa")

        # Mesmo comportamento no schema legado (32 bytes).
        legado = struct.pack("<I6fI", 10, nan, inf, -inf, 1.0, 2.0, nan, 0)
        d1 = webserver.decode_telemetry_payload(legado)
        self.assertIsNone(d1["channels"][0]["power_w"])
        self.assertIsNone(d1["temperatures"][0])
        json.dumps(d1, allow_nan=False)

        registrar(
            "TP05",
            campos_nao_finitos_testados=len(nao_finitos),
            campos_convertidos_para_None=sum(1 for v in nao_finitos.values() if v is None),
            json_estrito_ok=True,
            ocorrencias_NaN_Infinity_no_json=sum(texto.count(t) for t in ("NaN", "Infinity")),
            ponto_de_trilha_com_gps_nao_finito=ponto,
            gps_valid_informado_pelo_payload=d["gps"]["valid"],
            schema_legado_power_none=d1["channels"][0]["power_w"] is None,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
