# Data Contract Kit: first-time guide

[Project overview](README.md) · [Contributing](CONTRIBUTING.md)

## What this tool includes

A dependency-free Python CLI for checking a CSV file against a JSON data contract and classifying schema/rule evolution from an existing feed producer's perspective. It is useful as a local quality gate before an ingestion step.

| Learning topic | What you will explore |
| --- | --- |
| Contract schema | Types, header names, nullability, uniqueness and allowed values |
| Input validation | Structured report, violations and process exit codes |
| Diagnostic privacy | Error counts and bounded, redacted cell diagnostics |
| Contract drift | Producer-oriented compatibility: additive versus breaking |
| ETL quality gate | Route validation results before load without changing source files |

You need Python 3.10+ and Git (or download the repository ZIP). No dependencies, accounts, credentials, services or external data.

## 1. Open the project

```sh
git clone https://github.com/Vikram-Pagadala/data-contract-kit.git
cd data-contract-kit
python --version
python contractkit.py --help
```

Substitute `python3` if needed. All commands run from the repository root.

## 2. Validate a clean sample CSV

Open [examples/orders.json](examples/orders.json) and [examples/orders.csv](examples/orders.csv). The contract requires order IDs (unique integer), calendar dates, decimal amounts, restricted status values, and an optional boolean value called `confirmed` whose header must still be present.

```sh
python contractkit.py validate examples/orders.json examples/orders.csv
```

Expected report:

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

The process exits with code 0.

## 3. Explore validation errors and bounded diagnostics

```sh
python contractkit.py validate examples/orders.json examples/orders_invalid.csv --max-errors 2
```

Expected: two sample rows checked, five violations in total, `valid: false`, two stored diagnostic messages and `truncated: true`. The first two diagnostics identify the invalid date and decimal in logical CSV row 2 (header counts as 1), without echoing raw cell values.

The process exits with code 1, deliberately. A cap limits stored diagnostics, not the number of violations counted. When the error count exactly equals the cap, `truncated` is false. Clean files have zero errors and are not truncated. Use only sample data when experimenting; omitted raw cell values do not establish encrypted storage or total privacy protection.

Try a new copy of a sample file with an extra column, a missing required header, or a repeated integer ID. Read [tests/test_contractkit.py](tests/test_contractkit.py) for existing regression examples, including the merged error-cap and raw-value redaction tests.

## 4. Compare contracts

```sh
python contractkit.py diff examples/orders.json examples/orders_v2.json
```

Expected compatible result (exit code 0): `status` has additive change, `allowed values expanded`. V2 accepts cancelled orders in addition to the previous statuses.

For a smaller comparison, use [the baseline contract](examples/compatibility_old.json), [the additive revision](examples/compatibility_additive.json) and [the breaking revision](examples/compatibility_breaking.json). Each revision changes only one rule relative to the baseline.

```sh
python contractkit.py diff examples/compatibility_old.json examples/compatibility_additive.json
python contractkit.py diff examples/compatibility_old.json examples/compatibility_breaking.json
```

| Comparison | `compatible` | Change | Exit code |
| --- | --- | --- | --- |
| Old → additive | `true` | `status` (additive): allowed values expanded | 0 |
| Old → breaking | `false` | `note` (breaking): added required header (even nullable columns require a header) | 1 |

The additive revision accepts every previously allowed status and also accepts `cancelled`. The breaking revision accepts an empty `note` value, but requires the `note` column name in the CSV header. A CSV with just the old `status` header is no longer valid. Reversing the additive comparison is also breaking because the original contract rejects `cancelled`.

Compatibility is evaluated from existing producers: it asks whether old accepted inputs remain acceptable under the new contract. Adding a new header, even when nullable, is considered breaking because an older CSV lacks that header. This does not guarantee downstream business-semantic compatibility.

## 5. Interpret as an ingestion gate

| Exit code | Meaning | Illustrative pipeline response |
| --- | --- | --- |
| 0 | Valid file or compatible contract | Proceed with load |
| 1 | Validation errors or breaking changes | Stop/route for review |
| 2 | Malformed input, invalid contract, CLI or I/O error | Troubleshoot input or configuration |

The CLI only validates and reports; it does not move, quarantine, upload or load files. Your orchestrator or shell decides the next action based on the result.

## 6. Explore the source and verify

Open [contractkit.py](contractkit.py): follow the contract loader, parsed type and null rules, CSV validation, uniqueness tracking, compatibility diff and CLI dispatch.

```sh
python -m unittest discover -s tests -v
```

Test data is synthetic. CSV processing streams the rows, but uniqueness tracking uses memory proportional to distinct values. The tool only handles documented UTF-8 comma-separated CSV and JSON contracts. Cross-table relationships, warehouse checks, schema registry, distributed processing, secret handling and cloud adapters are outside its current scope.
