import tempfile
import unittest
from pathlib import Path

from plasticity_zbrush_bridge.metadata import BridgeMetadata, load_metadata, save_metadata


class MetadataTests(unittest.TestCase):
    def test_missing_metadata_returns_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_metadata(Path(tmp) / "missing.json"), BridgeMetadata())

    def test_round_trip_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bridge_metadata.json"
            metadata = BridgeMetadata("file", 10, 20, "tool")
            save_metadata(path, metadata)
            self.assertEqual(load_metadata(path), metadata)


if __name__ == "__main__":
    unittest.main()
