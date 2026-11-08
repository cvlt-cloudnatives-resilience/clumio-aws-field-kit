# Changelog

## v1.0.1 (2026-11-08)

- Wording only. Error messages say "trial" where they said "proof of concept", as the settings do. `tools/status.py` names the volume tag, `clumio-volume-profile`, when it finds nothing tagged.

## v1.0.0 (2026-11-08)

The first release.

- Protects S3, RDS, Aurora, EC2 and EBS volumes by tag, with one Clumio policy per workload, in one AWS account and Region. The steps run in order: [0-check](0-check/README.md), [1-connect](1-connect/README.md), a `2-protect-` folder per workload, then [3-prove](3-prove/README.md).
- Guards: wrong account or Region, a shorter PITR window, and a production destroy.
- `tools/status.py`: a preflight, who protects each tagged resource, a teardown check, and a report with one verdict: PROVEN, UNFINISHED or UNKNOWN.
- Going live: a fresh clone in your production account, with Terraform's state in S3: see [Production](docs/production.md).
- Seen live in a test account (us-west-2) on all five workloads, from clone to teardown, each with a console restore: see [proof/](proof/README.md).
