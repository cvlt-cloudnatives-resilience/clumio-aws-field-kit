#!/usr/bin/env python3
"""Point a fresh clone's Terraform state at your S3 bucket, before the first terraform init.

    tools/use_s3_state.py <bucket>
    tools/use_s3_state.py <bucket> --workshop <codename>

Writes backend.tf in 1-connect and in each 2-protect- folder, one key each, and tells each 2-protect-
folder where 1-connect's state is. It reads the account and Region from 1-connect/terraform.tfvars.
With --workshop, 1-connect is the facilitator's: it gets no backend.tf, and each 2-protect- folder and
proof/lab keep their state under workshop/<codename>/, so the facilitator can clear what a participant left.
Where the connection is read from is left to tools/kit.py join.
Nothing in AWS or Clumio changes, and the bucket is yours: create it first, in the same Region as your
data, with versioning and encryption on. Exit codes: 0 written, 1 refused, 2 no bucket named.
"""
import os
import re
import sys

from status import ROOT, read_settings

BUCKET_SHAPE = r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$"  # S3's rule. The name lands in a Terraform file.
CODENAME_SHAPE = r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$"  # tools/kit.py's codename. It lands in a key and a file.

BACKEND = '''terraform {{
  backend "s3" {{
    bucket       = "{bucket}"
    key          = "{key}"
    region       = "{region}"
    encrypt      = true
    use_lockfile = true
  }}
}}
'''

CONNECT_STATE = '''connect_backend = "s3"
connect_config = {{
  bucket = "{bucket}"
  key    = "{key}"
  region = "{region}"
}}
'''


def step_folders():
    """1-connect and every 2-protect- folder at the repository root, copies included."""
    return sorted(name for name in os.listdir(ROOT)
                  if os.path.isdir(os.path.join(ROOT, name)) and (name == "1-connect" or name.startswith("2-protect-")))


def workshop_folders():
    """A participant's folders: every 2-protect- folder, and the proof lab."""
    return [f for f in step_folders() if f != "1-connect"] + (["proof/lab"] if os.path.isdir(os.path.join(ROOT, "proof", "lab")) else [])


def state_key(settings, folder, codename=None):
    where = f"workshop/{codename}/{folder.replace('/', '-')}" if codename else folder
    return f"clumio/{settings['account_id']}/{settings['region']}/{where}/terraform.tfstate"


def write(folder, name, text):
    with open(os.path.join(ROOT, folder, name), "w", encoding="utf-8") as out:
        out.write(text)


def expected_backend(bucket, settings, folder, codename=None):
    return BACKEND.format(bucket=bucket, key=state_key(settings, folder, codename), region=settings["region"])


def refusal(bucket, settings, settings_result, folders, codename=None):
    """Why nothing may be written; None when everything can be. Running it again with the same bucket is
    fine, and adds any new folder, such as a second profile."""
    if not re.match(BUCKET_SHAPE, bucket):
        return f"{bucket!r} isn't a valid S3 bucket name."
    if codename is not None and not re.match(CODENAME_SHAPE, codename):
        return f"{codename!r} isn't a codename: lowercase letters, digits and dashes, as tools/kit.py codename gives."
    if settings_result[0] != "PASS":
        return settings_result[2]
    for folder in folders:
        backend_path = os.path.join(ROOT, folder, "backend.tf")
        if os.path.exists(backend_path):
            with open(backend_path, encoding="utf-8") as file:
                if file.read() != expected_backend(bucket, settings, folder, codename):
                    return f"{folder}/backend.tf is set to something else. Nothing was changed."
        elif os.path.exists(os.path.join(ROOT, folder, "terraform.tfstate")):
            # terraform init would offer to move this state, a trial's, to the production key.
            return f"{folder}/terraform.tfstate is local state. This is for a fresh clone. Nothing was changed."
    return None


def main(arguments):
    if len(arguments) not in (1, 3) or (len(arguments) == 3 and arguments[1] != "--workshop"):
        print("Usage: tools/use_s3_state.py <bucket> [--workshop <codename>]")
        return 2
    bucket = arguments[0]
    codename = arguments[2] if len(arguments) == 3 else None
    folders = workshop_folders() if codename is not None else step_folders()
    settings, settings_result = read_settings(os.path.join(ROOT, "1-connect", "terraform.tfvars"))
    problem = refusal(bucket, settings, settings_result, folders, codename)
    if problem:
        print(f"REFUSED: {problem}")
        return 1
    region = settings["region"]
    for folder in folders:
        write(folder, "backend.tf", expected_backend(bucket, settings, folder, codename))
        if folder.startswith("2-protect-") and codename is None:  # A workshop's connection is tools/kit.py join's to write.
            write(folder, "connect-state.auto.tfvars",
                  CONNECT_STATE.format(bucket=bucket, key=state_key(settings, "1-connect"), region=region))
    where = f"workshop/{codename}/" if codename else ""
    print(f"State goes to s3://{bucket}/clumio/{settings['account_id']}/{region}/{where}, for: {', '.join(folders)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
