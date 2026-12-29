# Mission Produce financials

Reconcile Mission Produce’s fiscal periods, segment performance and operating metrics. Separate quarterly values from cumulative disclosures.

**Fresh produce** · Python 3.11 · [Portfolio index](https://github.com/pedronipalhares/br-slaughter-ibge-extractor/tree/portfolio)

> **Download verified** · The live run produced 6 local file(s) and passed the runner’s output checks. This confirms retrieval at test time. It does not establish that every historical period is complete.

## Data and method

**Source** — `data.sec.gov`, `investors.missionproduce.com`

1. [mission_produce_financials](extractors/mission_produce_financials.py) → `MISSION_PRODUCE_FINANCIALS.csv`, `MISSION_PRODUCE_FINANCIALS_STATUS.csv`, `MISSION_PRODUCE_KPIS.csv` and additional files.

**Implementation guide** — [`parse_facts()`](extractors/mission_produce_financials.py#L44) · [`parse_release()`](extractors/mission_produce_financials.py#L88) · [`collect_release_vintages()`](extractors/mission_produce_financials.py#L169) · [`fetch()`](extractors/mission_produce_financials.py#L181) · [`collect_release_kpis()`](extractors/mission_produce_financials.py#L196) · [`run()`](extractors/mission_produce_financials.py#L202)

## Installation

Use an isolated environment. The commands below use macOS or Linux.

```sh
git clone https://github.com/pedronipalhares/mission-produce-financials-extractor.git
cd mission-produce-financials-extractor
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Access and configuration

The code does not require an API key. Access remains subject to the source provider’s terms and availability.

## Run and verify

```sh
python -m unittest -v
python run.py --check
python run.py
```

The tests load the source modules with outbound connections disabled and check local file writes, empty results, path containment and log redaction. The second command prints the [execution plan](source.json) without downloading data. The final command runs the pipeline.

## Outputs

Look under `datasets/`. The runner checks for populated files and reports how many were written during this run. A prior file can remain available when the source has no update. Check observation dates before using it.

| File or pattern | Fields and units |
| --- | --- |
| `MISSION_PRODUCE_FINANCIALS.csv` | `DATE`, `START_DATE`, `PERIOD_TYPE`, `METRIC`, `SEGMENT`, `VALUE`, `UNIT`, `FILED_DATE`, `ACCESSION`, `SOURCE`, `GAAP`, `RETRIEVED_AT` |
| `MISSION_PRODUCE_FINANCIALS_STATUS.csv` | `DATASET`, `STATUS`, `ROWS`, `FIRST_DATE`, `LAST_DATE`, `CHECKED_AT`, `SOURCE`, `NOTE` |
| `MISSION_PRODUCE_KPIS.csv` | `DATE`, `METRIC`, `SEGMENT`, `VALUE`, `UNIT`, `PERIOD_TYPE`, `PUBLISHED_DATE`, `SOURCE`, `GAAP`, `RETRIEVED_AT` |
| `MISSION_PRODUCE_KPIS_STATUS.csv` | `DATASET`, `STATUS`, `ROWS`, `FIRST_DATE`, `LAST_DATE`, `CHECKED_AT`, `SOURCE`, `NOTE` |
| `MISSION_PRODUCE_KPI_VINTAGES.csv` | `DATE`, `METRIC`, `SEGMENT`, `VALUE`, `UNIT`, `PERIOD_TYPE`, `PUBLISHED_DATE`, `SOURCE`, `GAAP`, `RETRIEVED_AT` |
| `MISSION_PRODUCE_KPI_VINTAGES_STATUS.csv` | `DATASET`, `STATUS`, `ROWS`, `FIRST_DATE`, `LAST_DATE`, `CHECKED_AT`, `SOURCE`, `NOTE` |

## Inspect a result

Run this from the repository root after a successful refresh.

```python
from pathlib import Path

import pandas as pd

files = sorted(Path("datasets").glob("MISSION_PRODUCE_FINANCIALS.csv"))
if not files:
    raise FileNotFoundError("Check the download summary and available products.")
frame = pd.read_csv(files[0], low_memory=False)
print(files[0].name, frame.shape)
print(frame.columns.tolist())
print(frame.tail(5).to_string(index=False))
```

## Troubleshooting and reproducibility

- **Access error** — Check the provider’s availability and your access rights. For HTTP 429, wait before retrying. Keep certificate verification enabled.
- **Empty or changed output** — Compare the source release with the expected fields above. Review the parser before filling gaps or treating missing values as zero.
- **Revision history** — Archive dated copies outside Git and record the retrieval date and source release. Re-running the same query can revise prior periods.

The repository tracks code and declared reference files. Credentials, local inputs, downloaded data, logs and virtual environments stay out of Git. Review the original provider’s terms before sharing derived data.
