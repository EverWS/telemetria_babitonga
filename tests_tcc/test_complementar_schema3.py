"""Verificação complementar (separada de TP01–TP05): payload completo schema 3.

Verifica, com DADOS SINTÉTICOS de teste, que o formato mais recente reconhecido
por ``decode_telemetry_payload`` (schema 3, 240 bytes) tem todos os blocos
decodificados nos offsets corretos: elétrico, térmico, inercial e navegação,
além de SoC, motor, alimentação e flags. Percorre a cadeia completa:
quadro binário -> FrameDecoder -> decode_telemetry_payload, e também a linha de
texto publicada pelo ReceiverLoRa (parse_receiver_line).
"""

from __future__ import annotations

import json
import math
import pathlib
import sys
import unittest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from web_dash import webserver  # noqa: E402
from construtores import TIPO_TELEMETRIA, alimentar, montar_quadro, payload_schema3  # noqa: E402
from observacoes import registrar  # noqa: E402

# Valores SINTÉTICOS (não são medições reais).
CANAIS = [
    (41.25, 10.5, 433.125, 1.5, 4.25, 0x10F),
    (42.5, 11.25, 478.125, 2.5, 5.5, 0x10F),
    (43.75, 12.0, 525.0, 3.5, math.nan, 0x00F),
    (50.5, -2.0, -101.0, -4.5, math.nan, 0x00F),
]
TEMPERATURAS = [20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5]
GPS = (1, 1, 9, -26.25, -48.625, 0.875, 6.5, 123.5)
IMU = (1, 0.125, -0.0625, 0.96875, 1.5, -2.25)
SOC = (78.5, 9.25, 1)
MOTOR = (1, 0, 120, 1500.0, 45.5, 38.5, 21.25, 50.375, 42.5)
FLAGS = (1 << 1) | (1 << 8)


class VerificacaoComplementarSchema3(unittest.TestCase):

    def _confere(self, d):
        aprox = lambda a, b: self.assertTrue(abs(a - b) < 1e-3, f"{a} != {b}")  # noqa: E731
        self.assertEqual(d["schema_version"], 3)
        self.assertEqual([c["id"] for c in d["channels"]], ["mppt_a", "mppt_b", "mppt_c", "battery"])
        for canal, esperado in zip(d["channels"], CANAIS):  # bloco elétrico
            for chave, valor in zip(("voltage_v", "current_a", "power_w", "energy_wh"), esperado[:4]):
                aprox(canal[chave], valor)
            self.assertEqual(canal["valid_flags"], esperado[5])
        self.assertIsNone(d["channels"][2]["flow_l_min"])
        for lido, esperado in zip(d["temperatures"], TEMPERATURAS):  # bloco térmico
            aprox(lido, esperado)
        g = d["gps"]  # navegação
        self.assertTrue(g["valid"])
        self.assertEqual((g["fix_quality"], g["satellites"]), (1, 9))
        for chave, valor in zip(("latitude", "longitude", "hdop", "speed_kn", "course_deg"), GPS[3:]):
            aprox(g[chave], valor)
        i = d["imu"]  # inercial
        self.assertTrue(i["valid"])
        aprox(i["accel_g"]["x"], IMU[1]); aprox(i["accel_g"]["y"], IMU[2]); aprox(i["accel_g"]["z"], IMU[3])
        aprox(i["pitch_deg"], IMU[4]); aprox(i["roll_deg"], IMU[5])
        aprox(d["battery_state"]["soc_pct"], SOC[0])
        aprox(d["battery_state"]["ah_from_full"], SOC[1])
        self.assertEqual(d["battery_state"]["soc_source"], "coulomb")
        m = d["motor"]
        self.assertTrue(m["valid"])
        self.assertEqual(m["age_ms"], 120)
        for chave, valor in zip(("rpm", "temperature_c", "fet_temperature_c", "input_current_a",
                                 "input_voltage_v", "duty_pct"), MOTOR[3:]):
            aprox(m[chave], valor)
        aprox(d["supply_5v_v"], 5.0)
        self.assertEqual(d["error_flags"], FLAGS)
        json.dumps(d, allow_nan=False)

    def test_complementar_schema3_completo_pela_cadeia_binaria_e_texto(self):
        payload = payload_schema3(
            canais=CANAIS, temperaturas=TEMPERATURAS, qtd_temperaturas=10, gps=GPS, imu=IMU,
            soc=SOC, motor=MOTOR, alimentacao_5v=5.0, flags_erro=FLAGS, timestamp_ms=123456,
        )
        self.assertEqual(len(payload), 240)

        # Caminho 1: quadro binário -> FrameDecoder -> decode_telemetry_payload.
        quadros, _ = alimentar(webserver.FrameDecoder(), montar_quadro(TIPO_TELEMETRIA, 42, payload))
        self.assertEqual(len(quadros), 1)
        d = webserver.decode_telemetry_payload(quadros[0].payload)
        self._confere(d)
        self.assertEqual(d["timestamp_ms"], 123456)

        # Caminho 2: linha de texto do ReceiverLoRa (com RSSI/SNR).
        linha = f"REV_B_FRAME type=1 seq=42 len={len(payload)} rssi=-94 snr=6.50 lost=0 payload={payload.hex().upper()}"
        quadro_linha = webserver.parse_receiver_line(linha)
        self.assertIsNotNone(quadro_linha)
        self.assertEqual((quadro_linha.rssi, quadro_linha.snr), (-94, 6.5))
        self._confere(webserver.decode_telemetry_payload(quadro_linha.payload))

        # Camada de estado do dashboard: snapshot e ponto de trilha.
        snapshot, ponto = webserver.DashboardState().update(quadro_linha)
        self.assertEqual(snapshot["link"]["rssi_dbm"], -94)
        self.assertIsNotNone(ponto)

        registrar(
            "COMPLEMENTAR",
            esquemas_reconhecidos="1 (32 B), 2 (188 B), 3 (240 B)",
            esquema_verificado=d["schema_version"],
            tamanho_payload=len(payload),
            blocos_conferidos="elétrico (4 canais), térmico (10), inercial (IMU), navegação (GPS), SoC, motor, 5 V, flags",
            caminhos="quadro binário + linha REV_B_FRAME + DashboardState",
            rssi_snr_linha=(quadro_linha.rssi, quadro_linha.snr),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
