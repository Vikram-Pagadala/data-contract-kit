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

    def test_error_truncation_cap_exact_and_zero_errors(self):
        sentinels = (
            "SYNTH_BAD_INT_999",
            "SYNTH_BAD_DATE_888",
            "SYNTH_BAD_DEC_777",
            "SYNTH_BAD_STATUS_666",
            "SYNTH_BAD_BOOL_555",
            "SYNTH_BAD_STATUS_444",
        )
        invalid_csv = self.write_csv(
            "order_id,order_date,amount,status,confirmed\n"
            "SYNTH_BAD_INT_999,SYNTH_BAD_DATE_888,SYNTH_BAD_DEC_777,SYNTH_BAD_STATUS_666,SYNTH_BAD_BOOL_555\n"
            "1,2026-01-02,10.00,pending,true\n"
            "1,2026-01-03,12.50,SYNTH_BAD_STATUS_444,false\n"
        )

        # Violations exceed a small positive cap: full count kept, stored list capped.
        capped = validate(self.doc, invalid_csv, max_errors=3)
        self.assertFalse(capped["valid"])
        self.assertEqual(capped["rows_checked"], 3)
        self.assertEqual(capped["error_count"], 7)
        self.assertEqual(len(capped["errors"]), 3)
        self.assertTrue(capped["truncated"])
        self.assertEqual([e["column"] for e in capped["errors"]], ["order_id", "order_date", "amount"])
        capped_json = json.dumps(capped)
        for raw_value in sentinels:
            self.assertNotIn(raw_value, capped_json)

        # Violations match the cap exactly: not truncated.
        exact = validate(self.doc, invalid_csv, max_errors=7)
        self.assertFalse(exact["valid"])
        self.assertEqual(exact["error_count"], 7)
        self.assertEqual(len(exact["errors"]), 7)
        self.assertFalse(exact["truncated"])
        exact_json = json.dumps(exact)
        for raw_value in sentinels:
            self.assertNotIn(raw_value, exact_json)

        # Zero errors: valid and not truncated.
        valid_csv = self.root / "valid.csv"
        valid_csv.write_text(
            "order_id,order_date,amount,status,confirmed\n"
            "10,2026-01-01,25.50,pending,true\n"
            "11,2026-01-02,30.00,completed,\n",
            encoding="utf-8",
        )
        clean = validate(self.doc, valid_csv, max_errors=2)
        self.assertTrue(clean["valid"])
        self.assertEqual(clean["rows_checked"], 2)
        self.assertEqual(clean["error_count"], 0)
        self.assertEqual(clean["errors"], [])
        self.assertFalse(clean["truncated"])

    def test_cli_error_truncation_and_redaction(self):
        sentinels = (
            "SYNTH_BAD_INT_999",
            "SYNTH_BAD_DATE_888",
            "SYNTH_BAD_DEC_777",
            "SYNTH_BAD_STATUS_666",
            "SYNTH_BAD_BOOL_555",
            "SYNTH_BAD_STATUS_444",
        )
        invalid_csv = self.write_csv(
            "order_id,order_date,amount,status,confirmed\n"
            "SYNTH_BAD_INT_999,SYNTH_BAD_DATE_888,SYNTH_BAD_DEC_777,SYNTH_BAD_STATUS_666,SYNTH_BAD_BOOL_555\n"
            "1,2026-01-02,10.00,pending,true\n"
            "1,2026-01-03,12.50,SYNTH_BAD_STATUS_444,false\n"
        )
        valid_csv = self.root / "valid.csv"
        valid_csv.write_text(
            "order_id,order_date,amount,status,confirmed\n"
            "10,2026-01-01,25.50,pending,true\n",
            encoding="utf-8",
        )

        def run(*args):
            return subprocess.run([sys.executable, "contractkit.py", *args], capture_output=True, text=True)

        capped = run("validate", "examples/orders.json", str(invalid_csv), "--max-errors", "2")
        self.assertEqual(capped.returncode, 1)
        payload = json.loads(capped.stdout)
        self.assertFalse(payload["valid"])
        self.assertEqual(payload["error_count"], 7)
        self.assertEqual(len(payload["errors"]), 2)
        self.assertTrue(payload["truncated"])
        for raw_value in sentinels:
            self.assertNotIn(raw_value, capped.stdout)
            self.assertNotIn(raw_value, capped.stderr)

        exact = run("validate", "examples/orders.json", str(invalid_csv), "--max-errors", "7")
        self.assertEqual(exact.returncode, 1)
        exact_payload = json.loads(exact.stdout)
        self.assertEqual(exact_payload["error_count"], 7)
        self.assertEqual(len(exact_payload["errors"]), 7)
        self.assertFalse(exact_payload["truncated"])

        clean = run("validate", "examples/orders.json", str(valid_csv), "--max-errors", "2")
        self.assertEqual(clean.returncode, 0)
        clean_payload = json.loads(clean.stdout)
        self.assertTrue(clean_payload["valid"])
        self.assertEqual(clean_payload["error_count"], 0)
        self.assertEqual(clean_payload["errors"], [])
        self.assertFalse(clean_payload["truncated"])

        non_positive = run("validate", "examples/orders.json", str(valid_csv), "--max-errors", "0")
        self.assertEqual(non_positive.returncode, 2)
        self.assertIn("--max-errors must be positive", non_positive.stderr)


if __name__ == "__main__":
    unittest.main()
