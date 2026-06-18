import asyncio
import struct
import unittest

from plasticity_zbrush_bridge.obj_io import MeshData
from plasticity_zbrush_bridge.plasticity_protocol import DEFAULT_PUT_OPTIONS, MessageType, PlasticityClient, _str


class FakeWs:
    def __init__(self):
        self.sent = b""

    async def send(self, message):
        self.sent = message


class ProtocolTests(unittest.TestCase):
    def test_put_some_message_contains_mesh_counts(self):
        ws = FakeWs()
        mesh = MeshData("tool", [0, 0, 0, 1, 0, 0, 0, 1, 0], [0, 1, 2], [3])
        asyncio.run(PlasticityClient("localhost:8980")._put_some(ws, mesh, "ZBrush", 123))
        message_type, message_id = struct.unpack_from("<II", ws.sent, 0)
        self.assertEqual(message_type, MessageType.PUT_SOME_1.value)
        self.assertEqual(message_id, 1)
        self.assertIn(struct.pack("<I", 123), ws.sent)
        self.assertIn(struct.pack("<Q", DEFAULT_PUT_OPTIONS), ws.sent)
        self.assertIn(struct.pack("<II", 1, 3), ws.sent)

    def test_decode_put_some_result_returns_real_ids(self):
        response = struct.pack("<III", MessageType.PUT_SOME_1.value, 7, 200)
        response += struct.pack("<I", 0)
        response += struct.pack("<I", 1)
        response += _str("zbrush-current-tool")
        response += struct.pack("<II", 321, 654)
        self.assertEqual(PlasticityClient("x")._decode_put_some_result(response), (321, 654))

    def test_decode_put_some_result_rejects_zero_ids(self):
        response = struct.pack("<III", MessageType.PUT_SOME_1.value, 7, 200)
        response += struct.pack("<I", 0)
        response += struct.pack("<I", 1)
        response += _str("zbrush-current-tool")
        response += struct.pack("<II", 0, 0)
        with self.assertRaisesRegex(RuntimeError, "invalid item ids"):
            PlasticityClient("x")._decode_put_some_result(response)


if __name__ == "__main__":
    unittest.main()
