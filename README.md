# Data Contract Kit

**Catch bad CSV data and incompatible schema changes before ingestion.**

A dependency-free Python CLI for validating files against a versioned JSON data contract and checking whether a new contract can accept data produced under the previous version. Useful as a small pre-ingestion gate in batch ETL and ELT workflows.

## Quick start

Requires Python 3.10 or newer. No account, credentials, network calls or dependencies.

```sh
git clone https://github.com/Vikram-Pagadala/data-contract-kit.git
cd data-contract-kit
python contractkit.py validate examples/orders.json examples/orders.csv
python contractkit.py validate examples/orders.json examples/orders_invalid.csv --max-errors 10
python contractkit.py diff examples/orders.json examples/orders_v2.json
python -m unittest discover -s tests -v
```

The invalid example deliberately exits with code 1. Every sample record is synthetic.

```json
{
  "contract": "synthetic-orders",
  "rows_checked": 3,
  "valid": true,
  "error_count": 0,
  "errors": [],
  "truncated": false
}
```

## How it works

```mermaid
flowchart LR
  C[Versioned JSON contract] --> V[Contract loader]
  F[Incoming CSV] --> Q[Validation engine]
  V --> Q
  Q --> R[JSON report + exit code]
  R --> G{Ingestion gate}
  G -->|Valid| L[Load data]
  G -->|Invalid| H[Quarantine or investigate]
  O[Old contract] --> D[Compatibility diff]
  N[New contract] --> D
  D --> R
```

The CLI itself does not load, quarantine or move files. A pipeline orchestrator decides what to do based on the exit code.

## Contract format

```json
{
  "name": "example-orders",
  "allow_extra_columns": false,
  "columns": [
    {"name": "order_id", "type": "integer", "unique": true},
    {"name": "order_date", "type": "date"},
    {"name": "amount", "type": "decimal"},
    {"name": "status", "type": "string", "allowed": ["completed", "pending"]},
    {"name": "confirmed", "type": "boolean", "nullable": true}
  ]
}
```

- **Types:** string (unchanged), integer (signed base-10 digits), decimal (finite base-10 numbers, no exponents), boolean (exactly `true` or `false`), date (valid calendar date, YYYY-MM-DD).
- **Nullability:** an empty CSV field is null. All columns default to non-nullable; whitespace is not null. A nullable column still requires a header.
- **Uniqueness:** optional per-column uniqueness across non-null parsed values (e.g., integer `01` equals `1`). No composite keys.
- **Allowed values:** optional non-empty array of CSV-form strings, compared by parsed value. Nulls are controlled by nullability.
- **Headers:** order-independent. Header names must be unique/non-empty, required columns present, and extra columns forbidden unless explicitly permitted.

Reports use logical CSV record numbers (header = 1), not physical file lines. Error messages intentionally omit raw cell values. The validator counts all errors but bounds the stored diagnostics with `--max-errors` (default 100).

## Contract evolution

`python contractkit.py diff OLD.json NEW.json` checks whether files accepted under OLD still satisfy NEW, **from an existing producer's perspective**. Adding a header, removing a column when extras are forbidden, changing types, tightening nullability/uniqueness, and restricting allowed values are classified as breaking. Relaxing restrictions is classified as additive. A nullable new field is still breaking because older files lack its header. A removed column is additive in this direction only when extras are permitted.

This is a conservative static comparison, not a guarantee that downstream consumers or business semantics remain compatible; column name changes are removal/addition.

## Pipeline integration

Run validation in a CI job or before a copy/load task using a command runner. Route exit 0 to ingestion, exit 1 to investigation and exit 2 to configuration or file-read troubleshooting.

| Code | Meaning |
| --- | --- |
| 0 | Valid file / compatible contract |
| 1 | Data violations / breaking changes |
| 2 | Malformed input, invalid contract, I/O or CLI error |

## Limits

This is a local reference tool, not a distributed data validator. CSV rows stream from disk, but uniqueness tracking uses memory proportional to distinct values in unique columns. Only comma-separated UTF-8 CSV and the documented JSON contract syntax are supported. There is no cross-table referential integrity, live warehouse validation, schema registry, secret management, or cloud deployment integration. No row data is sent over a network.

## Contribute

Bug reports, documentation and test improvements welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), and [SECURITY.md](SECURITY.md).

[MIT License](LICENSE)
