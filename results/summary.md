## Analyzer test on seeded errors

| Error code | Programs | Rejected | Correct code reported |
| --- | --- | --- | --- |
| E001 | 3 | 3 | 3 |
| E002 | 3 | 3 | 3 |
| E003 | 3 | 3 | 3 |
| E004 | 1 | 1 | 1 |
| E005 | 2 | 2 | 2 |
| E006 | 1 | 1 | 1 |
| S001 | 2 | 2 | 2 |
| **All** | 15 | 15 | 15 |

Valid example programs accepted: 3/3

## Benchmark results

| Metric | (a) Free-text DSL | (b) Schema JSON | (c) a + repair | (c) b + repair |
| --- | --- | --- | --- | --- |
| Syntax pass rate (first attempt) | 97.2% (35/36) | 100.0% (36/36) | 94.4% (34/36) | 100.0% (36/36) |
| Fully verified on first attempt | 94.4% (34/36) | 91.7% (33/36) | 94.4% (34/36) | 91.7% (33/36) |
| Verified after repair (final) | 94.4% (34/36) | 91.7% (33/36) | 100.0% (36/36) | 100.0% (36/36) |
| Task success (verified and expected steps) | 94.4% (34/36) | 91.7% (33/36) | 100.0% (36/36) | 97.2% (35/36) |
| First-attempt failures on valid prompts | 0.0% (0/22) | 0.0% (0/22) | 0.0% (0/22) | 0.0% (0/22) |
| First-attempt failures on trap prompts | 14.3% (2/14) | 21.4% (3/14) | 14.3% (2/14) | 21.4% (3/14) |
| Mean tokens per prompt | 332.3 | 797.4 | 360.9 | 883.6 |
| API crashes | 0 | 0 | 0 | 0 |

## Repair convergence

| Retry | (c) a + repair fixed | (c) a + repair cumulative | (c) b + repair fixed | (c) b + repair cumulative |
| --- | --- | --- | --- | --- |
| 1 | 2 | 100.0% (2/2) | 3 | 100.0% (3/3) |
| 2 | 0 | 100.0% (2/2) | 0 | 100.0% (3/3) |
| 3 | 0 | 100.0% (2/2) | 0 | 100.0% (3/3) |

## Verified rate by workflow

| Workflow | a verified | b verified | c_a verified | c_b verified |
| --- | --- | --- | --- | --- |
| extraction | 88.9% (8/9) | 100.0% (9/9) | 100.0% (9/9) | 100.0% (9/9) |
| classification | 100.0% (11/11) | 90.9% (10/11) | 100.0% (11/11) | 100.0% (11/11) |
| summarize_critique | 93.8% (15/16) | 87.5% (14/16) | 100.0% (16/16) | 100.0% (16/16) |

## First-attempt error codes

| First-attempt error code | a | b | c_a | c_b |
| --- | --- | --- | --- | --- |
| E002 | 1 | 1 | 0 | 1 |
| E003 | 0 | 1 | 0 | 1 |
| E005 | 0 | 1 | 0 | 1 |
| S001 | 1 | 0 | 2 | 0 |

## Workflows x 20 inputs (live)

| Workflow | Runs completed | Schema validity (first try) | Retry recovery | Token overhead from retries | Tokens per run |
| --- | --- | --- | --- | --- | --- |
| extraction | 20/20 | 100.0% (48/48) | no failures | 0.0% (0/5873) | 293.6 |
| classification | 20/20 | 100.0% (40/40) | no failures | 0.0% (0/5407) | 270.4 |
| summarize_critique | 20/20 | 100.0% (40/40) | no failures | 0.0% (0/7692) | 384.6 |

Live API tokens this run (uncached calls only): prompt 20238, completion 2469
