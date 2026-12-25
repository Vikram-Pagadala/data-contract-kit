import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest
from contractkit import load_contract, validate, drift


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.doc = load_contract("examples/orders.json")

    def write_csv(self, content):
        p = self.root / "data.csv"
        p.write_text(content, encoding="utf-8")
        return p

    def test_valid_example(self):
        result = validate(self.doc, "examples/orders.csv")
        self.assertTrue(result["valid"])
        self.assertEqual(result["rows_checked"], 3)

    def test_invalid_example(self):
        result = validate(self.doc, "examples/orders_invalid.csv", 2)
        self.assertEqual(result["error_count"], 5)
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["errors"]), 2)

    def test_missing_and_duplicate_headers(self):
        result = validate(self.doc, self.write_csv("order_id,order_id\n1,2\n"))
        self.assertFalse(result["valid"])
        self.assertEqual(result["rows_checked"], 0)

    def test_width_error(self):
        result = validate(self.doc, self.write_csv("order_id,order_date,amount,status,confirmed\n1\n"))
        self.assertEqual(result["error_count"], 1)

    def test_null_and_parsed_uniqueness(self):
        result = validate(self.doc, self.write_csv(
            "order_id,order_date,amount,status,confirmed\n"
            "01,2026-01-01,1,pending,\n1,2026-01-01,1,,\n"))
        self.assertEqual(result["error_count"], 2)

    def test_contract_rejects_type_and_duplicate_names(self):
        for mutation in ({"name": "amount", "type": "foo"},
                         {"name": "order_id", "type": "integer"}):
            doc = json.loads(json.dumps(self.doc))
            doc["columns"].append(mutation)
            path = self.root / "bad.json"
            path.write_text(json.dumps(doc))
            with self.assertRaises(ValueError):
                load_contract(path)

    def test_drift(self):
        v2 = load_contract("examples/orders_v2.json")
        self.assertTrue(drift(self.doc, v2)["compatible"])
        self.assertFalse(drift(v2, self.doc)["compatible"])
        v2["columns"].append({"name": "new", "type": "string", "nullable": True, "unique": False})
        self.assertFalse(drift(self.doc, v2)["compatible"])

    def test_cli_exit_codes(self):
        def run(*args):
            return subprocess.run([sys.executable, "contractkit.py", *args], capture_output=True, text=True)
        self.assertEqual(run("validate", "examples/orders.json", "examples/orders.csv").returncode, 0)
        self.assertEqual(run("validate", "examples/orders.json", "examples/orders_invalid.csv").returncode, 1)
        self.assertEqual(run("validate", "missing.json", "examples/orders.csv").returncode, 2)


if __name__ == "__main__":
    unittest.main()
