"""
Pruebas de la integración con IA sin llamar a la API (cliente simulado). Usa APPDATA temporal.
"""

import html
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import ai

SESSION = {
    "vin": "1N4AZ0CP5GC300000",
    "vehicle": {"make": "Nissan", "model": "Leaf", "year": 2016},
    "voltage": 12.4,
    "dtcs": [{"code": "P0301", "kind": "Almacenado", "ecu": "Motor", "description": "Falla cilindro 1"}],
    "readiness": [{"ecu": "Motor", "mil": True, "ignition": "Chispa", "monitors": [["Catalizador", "Incompleto"]]}],
    "mode06": [{"passed": False, "mid_name": "Catalizador B1", "tid_name": "Eficiencia", "value": 1, "unit": "",
                "min": 0, "max": 0.5}],
    "battery_test": {"steps": {"rest": {"value": 12.5, "tone": "ok", "text": "bien"}}},
}


class ContextTests(unittest.TestCase):
    def test_context_has_data_but_not_vin(self):
        ctx = ai.build_context(SESSION, {"datetime": "2026-10-01", "dtcs": [], "voltage": 12.6})
        self.assertIn("Nissan Leaf 2016", ctx)
        self.assertIn("P0301", ctx)
        self.assertIn("ENCENDIDA", ctx)
        self.assertIn("FALLA Catalizador B1", ctx)
        self.assertIn("reposo: 12.50 V", ctx)
        self.assertIn("Escaneo anterior", ctx)
        self.assertNotIn(SESSION["vin"], ctx)

    def test_markdown_to_html(self):
        out = ai.turns_to_html([
            {"role": "user", "text": "¿Puedo manejar?"},
            {"role": "assistant", "text": "## Resumen\nTodo **bien**.\n- uno\n1. dos\n"},
        ], html.escape)
        self.assertIn("<h3>Resumen</h3>", out)
        self.assertIn("<b>bien</b>", out)
        self.assertIn("<li>uno</li><li>dos</li>", out)


class KeyStorageTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"APPDATA": d, "ANTHROPIC_API_KEY": ""}):
            ai.save_api_key("sk-ant-api03-PRUEBA-1234567890")
            with open(os.path.join(d, "OBDScanner", "ia_clave.bin"), "rb") as fh:
                raw = fh.read()
            self.assertNotIn(b"PRUEBA", raw)          # no queda en texto plano
            self.assertEqual(ai.load_api_key(), "sk-ant-api03-PRUEBA-1234567890")
            ai.save_api_key("")
            self.assertEqual(ai.load_api_key(), "")


class _FakeStream:
    def __init__(self, parts, stop="end_turn"):
        self.parts, self.stop = parts, stop

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        for p in self.parts:
            yield SimpleNamespace(type="content_block_delta", delta=SimpleNamespace(type="text_delta", text=p))

    def get_final_message(self):
        usage = SimpleNamespace(input_tokens=1000, output_tokens=500, cache_creation_input_tokens=0,
                                cache_read_input_tokens=0)
        content = [{"type": "text", "text": "".join(self.parts)}]
        return SimpleNamespace(usage=usage, stop_reason=self.stop, to_dict=lambda: {"content": content})


class ConversationTests(unittest.TestCase):
    def test_flow(self):
        conv = ai.AiConversation("sk-test", SESSION)
        calls = []

        def fake_stream(**kw):
            calls.append(dict(kw, messages=list(kw["messages"])))
            return _FakeStream(["Hola ", "mundo"])

        conv.client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=fake_stream)))
        chunks = []
        self.assertEqual(conv.ask(on_text=chunks.append), "Hola mundo")
        self.assertEqual(chunks, ["Hola ", "mundo"])
        kw = calls[0]
        self.assertEqual(kw["model"], "claude-opus-5-5")
        self.assertEqual(kw["fallbacks"], "default")
        self.assertIn("P0301", kw["messages"][0]["content"])
        conv.ask("¿Puedo manejar?")
        self.assertEqual([m["role"] for m in calls[1]["messages"]], ["user", "assistant", "user"])
        self.assertEqual(len(conv.turns), 4)
        self.assertAlmostEqual(conv.cost_usd, 2 * (1000 * 4 + 500 * 20) / 1e6)

    def test_error_keeps_history_clean(self):
        conv = ai.AiConversation("sk-test", SESSION)

        def boom(**kw):
            raise RuntimeError("sin red")

        conv.client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=boom)))
        with self.assertRaises(RuntimeError):
            conv.ask()
        self.assertEqual(conv.messages, [])
        self.assertEqual(conv.turns, [])


if __name__ == "__main__":
    unittest.main()
