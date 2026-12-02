# Changelog

## Unreleased

- A workshop in GitHub Codespaces: [Workshop](docs/workshop.md). On one connected account, however it was connected (CloudFormation, the console or this kit), each participant protects any workload under `gold-<GitHub user>`, with their state in the workshop's bucket. Tested offline only.
- Optional mise: `mise.toml` pins Terraform 1.17.2, the AWS CLI 2.42.7 and Python 3.9, and runs each step's command. Every folder shares one provider cache.
- `tools/status.py --profile` and `--shared-connection`. `tools/use_s3_state.py --workshop <codename>`. `tools/kit.py`, for the tasks.
- `check.sh` refuses an unattended apply in mise's files or the Codespace, and a `devcontainer.json` that isn't JSON.

## v1.0.1 (2026-11-08)

- Wording only. Error messages say "trial" where they said "proof of concept", as the settings do. `tools/status.py` names the volume tag, `clumio-volume-profile`, when it finds nothing tagged.

## v1.0.0 (2026-11-08)

The first release.

- Protects S3, RDS, Aurora, EC2 and EBS volumes by tag, with one Clumio policy per workload, in one AWS account and Region. The steps run in order: [0-check](0-check/README.md), [1-connect](1-connect/README.md), a `2-protect-` folder per workload, then [3-prove](3-prove/README.md).
- Guards: wrong account or Region, a shorter PITR window, and a production destroy.
- `tools/status.py`: a preflight, who protects each tagged resource, a teardown check, and a report with one verdict: PROVEN, UNFINISHED or UNKNOWN.
- Going live: a fresh clone in your production account, with Terraform's state in S3: see [Production](docs/production.md).
- Seen live in a test account (us-west-2) on all five workloads, from clone to teardown, each with a console restore: see [proof/](proof/README.md).
