#!/usr/bin/env python3
"""Helpers for the mise tasks in mise.toml and mise.workshop.toml. Each prints what it did; nothing in
AWS or Clumio changes.

  tools/kit.py folder <target>     the folder a target plans in: connect, s3, rds, aurora, ec2, ebs or lab
  tools/kit.py codename            the workshop codename: KIT_CODENAME, or else GITHUB_USER, lowercased
  tools/kit.py profile             the workshop profile: gold-<codename>
  tools/kit.py settings <target>   a workshop terraform.tfvars from settings.example, with the profile set
  tools/kit.py join                a workshop on the facilitator's connection: 1-connect's settings for
                                   tools/status.py, and each folder's state under workshop/<codename>/
  tools/kit.py aws-login           the temporary AWS credentials you were given, as the workshop profile

Exit codes: 0 done; 1 refused, with why; 2 not a command or target. Runs on macOS's stock Python 3.9.
"""
import configparser
import getpass
import hashlib
import json
import os
import re
import subprocess
import sys

import use_s3_state
from status import GLOBAL_UNIT, ROOT, SETTING_SHAPES, read_settings

TARGETS = {"connect": "1-connect", "s3": "2-protect-s3", "rds": "2-protect-rds", "aurora": "2-protect-aurora",
           "ec2": "2-protect-ec2", "ebs": "2-protect-ebs", "lab": "proof/lab"}
# The profile rule in modules/protect: 1 to 30 lowercase letters, digits or dashes. "gold-" leaves 25.
PROFILE_PREFIX = "gold-"
CODENAME_LIMIT = 30 - len(PROFILE_PREFIX)
GITHUB_NAME = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")
# What a participant needs from the facilitator, as tools/status.py names it, and where it may come from.
JOIN_VALUES = (("account_id", "KIT_ACCOUNT_ID", "The shared AWS account ID"),
               ("region", "KIT_REGION", "The Region it's connected in"),
               ("organizational_unit", "KIT_UNIT", 'The Clumio organizational unit ("global" or its ID)'),
               ("mode", "KIT_MODE", 'The connection\'s mode ("trial")'),
               ("bucket", "KIT_STATE_BUCKET", "The workshop's state bucket"))
JOINED = '''# Shared connection: your facilitator applied 1-connect in this account and Region.
# Written by tools/kit.py join, for tools/status.py. Never plan or apply 1-connect here.
account_id          = "{account_id}"
region              = "{region}"
organizational_unit = "{organizational_unit}"
mode                = "{mode}"
'''
# The connection a workshop uses was made outside this clone: by the facilitator's own clone, CloudFormation
# or the console. Each 2-protect- folder reads the same five values as from 1-connect's state, from a state
# file that holds outputs only. It lives outside 1-connect/, so nobody takes it for the connection's own state.
CONNECTION_STATE = os.path.join(".workshop", "connect.tfstate")
CONNECT_LOCAL = '''connect_backend = "local"
connect_config = {{
  path = "../{path}"
}}
'''
WORKLOADS = ["s3", "rds", "aurora", "ec2", "ebs"]
NO_CODENAME = ("REFUSED: no codename. In a Codespace it comes from GITHUB_USER; elsewhere, export KIT_CODENAME "
               "(lowercase letters, digits and dashes).")


def codename(env):
    """KIT_CODENAME, or else GITHUB_USER, lowercased; empty when neither can name a profile. A name too long
    for the profile keeps its first 20 characters, then a dash and 4 of its SHA-256, so two never collide."""
    name = (env.get("KIT_CODENAME") or env.get("GITHUB_USER") or "").lower()
    if not GITHUB_NAME.match(name):
        return ""
    if len(name) > CODENAME_LIMIT:
        name = name[:20].rstrip("-") + "-" + hashlib.sha256(name.encode()).hexdigest()[:4]
    return name


def profile(env):
    name = codename(env)
    return PROFILE_PREFIX + name if name else ""


def folder(target, env):
    if target not in TARGETS:
        print(f"Not a target: {target}. Use one of: {', '.join(TARGETS)}.")
        return 2
    if target == "connect" and env.get("KIT_SHARED_CONNECTION") == "1":
        print("REFUSED: this workshop uses your facilitator's connection. 1-connect is theirs: "
              "never plan or apply it here. Go on with a 2-protect- target.")
        return 1
    print(TARGETS[target])
    return 0


def settings(target, env):
    if target not in TARGETS or target == "connect":
        print(f"Not a workshop target: {target}. Use one of: {', '.join(t for t in TARGETS if t != 'connect')}.")
        return 2
    name = profile(env)
    if not name:
        print(NO_CODENAME)
        return 1
    where = TARGETS[target]
    path = os.path.join(ROOT, where, "terraform.tfvars")
    if os.path.exists(path):
        print(f"REFUSED: {where}/terraform.tfvars is already there. It's yours: edit it, or delete it to start again.")
        return 1
    with open(os.path.join(ROOT, where, "settings.example"), encoding="utf-8") as file:
        text = file.read()
    if target == "lab":
        connection, result = read_settings(os.path.join(ROOT, "1-connect", "terraform.tfvars"))
        if result[0] != "PASS":
            print("REFUSED: the lab needs the shared connection's account and Region. Run: mise run join")
            return 1
        text = (text.replace('"ACCOUNT-ID-REPLACE-THIS"', f'"{connection["account_id"]}"')
                    .replace('"REGION-REPLACE-THIS"', f'"{connection["region"]}"')
                    .replace('"PROFILE-REPLACE-THIS"', f'"{name}"'))
    else:
        text = re.sub(r'(?m)^(name\s*=\s*)"gold"', lambda found: f'{found.group(1)}"{name}"', text, count=1)
    with open(path, "w", encoding="utf-8") as out:
        out.write(text)
    print(f"Wrote {where}/terraform.tfvars, profile {name}. Read it, and change any value you want before you plan:\n")
    print(text)
    return 0


def join(env, run, ask, signed_in, owns):
    name = codename(env)
    if not name:
        print(NO_CODENAME)
        return 1
    values = {}
    try:
        for key, variable, question in JOIN_VALUES:
            if key == "bucket" and variable in env:  # Set empty on purpose: state stays in this Codespace.
                values[key] = env[variable]
                continue
            values[key] = env.get(variable) or (signed_in() if key == "account_id" else None) or ask(f"{question} ({variable}): ").strip()
    except EOFError:
        print("\nREFUSED: no terminal to ask in. Run tools/kit.py join in the terminal, or export "
              + ", ".join(variable for _, variable, _ in JOIN_VALUES) + " first. Nothing was written.")
        return 1
    problems = [f'{key} is "{values[key]}": set it to {meaning}'
                for key, (shape, meaning) in SETTING_SHAPES.items() if not re.match(shape, values[key])]
    if problems:
        print("REFUSED: " + "; ".join(problems) + ". Nothing was written.")
        return 1
    # A bucket name is global: one in another account, or a name someone took, must never get this state.
    if values["bucket"] and not owns(values["bucket"], values["account_id"]):
        print(f"REFUSED: the bucket {values['bucket']} isn't in account {values['account_id']}, or doesn't exist yet. "
              "Your facilitator creates it (docs/workshop.md). Nothing was written.")
        return 1
    text = JOINED.format(**values)
    path = os.path.join(ROOT, "1-connect", "terraform.tfvars")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as file:
            if file.read() != text:
                print("REFUSED: 1-connect/terraform.tfvars names another connection. Nothing was written. "
                      "A Codespace joins one workshop: make a new Codespace for another.")
                return 1
    else:
        with open(path, "w", encoding="utf-8") as out:
            out.write(text)
    write_connection(values)
    if not values["bucket"]:
        print("Your state stays in this Codespace: take your part down before you delete it (docs/workshop.md).")
    else:
        if use_s3_state.main([values["bucket"], "--workshop", name]) != 0:
            return 1
        # Each folder was initialised on local state when the Codespace was built. It holds no state yet,
        # so -reconfigure moves nothing: it points the folder at its key in the bucket.
        for where in use_s3_state.workshop_folders():
            if run(["terraform", "init", "-input=false", "-reconfigure", "-lockfile=readonly"], where) != 0:
                print(f"FAIL  terraform init in {where}. Check your AWS sign-in (mise run aws-login), then run: mise run join")
                return 1
    print(f"Joined {values['account_id']}/{values['region']} as {name}. Next: mise run settings lab, or mise run settings <workload>.")
    return 0


def write_connection(values):
    """The connection's five values as a state file with outputs only, and each 2-protect- folder reading it."""
    unit = GLOBAL_UNIT if values["organizational_unit"] == "global" else values["organizational_unit"]
    kit_output = {"account_id": values["account_id"], "region": values["region"], "organizational_unit_id": unit,
                  "unit_context": unit, "mode": values["mode"], "workloads": WORKLOADS}
    kinds = {key: "string" for key in kit_output}
    kinds["workloads"] = ["list", "string"]
    # Only what terraform_remote_state reads: Terraform 1.17.2 read this shape (2-protect-s3's plan, 2026-12-02).
    # It holds no lineage, so nothing takes it for a state Terraform wrote.
    state = {"version": 4, "serial": 1, "outputs": {"kit": {"value": kit_output, "type": ["object", kinds]}}, "resources": []}
    os.makedirs(os.path.join(ROOT, os.path.dirname(CONNECTION_STATE)), exist_ok=True)
    with open(os.path.join(ROOT, CONNECTION_STATE), "w", encoding="utf-8") as out:
        json.dump(state, out, indent=2)
    for where in use_s3_state.step_folders():
        if where.startswith("2-protect-"):
            with open(os.path.join(ROOT, where, "connect-state.auto.tfvars"), "w", encoding="utf-8") as out:
                out.write(CONNECT_LOCAL.format(path=CONNECTION_STATE))


def aws_login(env, ask):
    """The facilitator's temporary credentials, saved as the workshop profile that mise.workshop.toml names.
    They go to AWS's own credentials file, readable only by you, never to this repository."""
    keys = ("aws_access_key_id", "aws_secret_access_key", "aws_session_token")
    try:
        answers = [ask("AWS access key ID: ").strip(), ask("AWS secret access key (hidden): ", secret=True).strip(),
                   ask("AWS session token (hidden): ", secret=True).strip()]
    except EOFError:
        print("\nREFUSED: no terminal to ask in. Run tools/kit.py aws-login in the terminal. Nothing was written.")
        return 1
    if not all(answers):
        print("REFUSED: all three values are needed. Nothing was written.")
        return 1
    path = env.get("AWS_SHARED_CREDENTIALS_FILE") or os.path.expanduser("~/.aws/credentials")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    saved = configparser.ConfigParser()
    saved.read(path)
    saved["workshop"] = dict(zip(keys, answers))
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as out:
        saved.write(out)
    os.chmod(path, 0o600)
    print("Saved as the AWS profile workshop. When they expire, run this again. Next: mise run join")
    return 0


def aws_account():
    """The account the AWS sign-in is for, or None."""
    answer = subprocess.run(["aws", "sts", "get-caller-identity", "--query", "Account", "--output", "text"],
                            capture_output=True, text=True)
    return answer.stdout.strip() if answer.returncode == 0 else None


def bucket_owned_by(bucket, account):
    """True when the bucket exists and that account owns it. S3 answers 403 for anyone else's."""
    return subprocess.run(["aws", "s3api", "head-bucket", "--bucket", bucket, "--expected-bucket-owner", account],
                          capture_output=True, text=True).returncode == 0


def run_in(command, where):
    return subprocess.run(command, cwd=os.path.join(ROOT, where)).returncode


def ask_person(prompt, secret=False):
    return getpass.getpass(prompt) if secret else input(prompt)


def main(arguments, env=os.environ, run=run_in, ask=ask_person, signed_in=aws_account, owns=bucket_owned_by):
    command, rest = (arguments[0], arguments[1:]) if arguments else ("", [])
    if command == "codename" and not rest:
        print(codename(env))
        return 0
    if command == "profile" and not rest:
        print(profile(env))
        return 0
    if command == "folder" and len(rest) == 1:
        return folder(rest[0], env)
    if command == "settings" and len(rest) == 1:
        return settings(rest[0], env)
    if command == "join" and not rest:
        return join(env, run, ask, signed_in, owns)
    if command == "aws-login" and not rest:
        return aws_login(env, ask)
    print(__doc__.split("\n\n")[1])
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
