# VeriTrellis JavaScript pilot

This project checks that a negative discount raises a `RangeError`. The [mapping](test-mappings.yaml) links scenario `DIS-001-01` to the Node.js test selected by [veritrellis.toml](veritrellis.toml).

## What the workflow checks

The [GitHub Actions workflow](.github/workflows/verify.yml) downloads the pinned VeriTrellis package and verifies its SHA-256 digest. The [CI helper](ci_verify.py) records evidence and evaluates [release.toml](release.toml). The job summary links to the plans, HTML and JSON reports, gate decision and badges.

| Run | Platform | Expected result |
| --- | --- | --- |
| Push to `main` | Linux, Windows and macOS | All three jobs pass. |
| Push to `demo/failing-discount` | Linux | The negative discount test fails and the gate reports `FAILED`. |
| [Regression PR](https://github.com/ignaciosp82/VeriTrellis-js-pilot/pull/1) | Linux | `REGRESSION` with a passing base and failing proposed revision. |
| [Recovery PR](https://github.com/ignaciosp82/VeriTrellis-js-pilot/pull/2) | Linux | `FIXED` with a failing base and passing proposed revision. |

The two PRs stay open for repeatable release checks. An installation or execution error is not evidence of a regression.

## Reuse the example

Copy the workflow, `ci_verify.py` and `release.toml`, then configure your own requirements, mappings and verification profiles. See [the downstream guide](https://github.com/ignaciosp82/VeriTrellis/tree/main/examples/downstream-js) for setup instructions and the GitLab CI template.
