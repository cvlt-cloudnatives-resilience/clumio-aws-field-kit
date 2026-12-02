"""tools/kit.py: expected values are written out by hand. The long name's hash came from shasum -a 256."""
import configparser
import contextlib
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import kit  # noqa: E402
import use_s3_state  # noqa: E402

LONG_USER = "a-very-long-github-username-of-39-chars"  # 39 characters, GitHub's longest

JOINED_SETTINGS = '''# Shared connection: your facilitator applied 1-connect in this account and Region.
# Written by tools/kit.py join, for tools/status.py. Never plan or apply 1-connect here.
account_id          = "123456789012"
region              = "ap-southeast-2"
organizational_unit = "global"
mode                = "trial"
'''

# Where each 2-protect- folder reads the connection from in a workshop: join's own file, never 1-connect's state.
CONNECT_LOCAL = '''connect_backend = "local"
connect_config = {
  path = "../.workshop/connect.tfstate"
}
'''

GLOBAL = "00000000-0000-0000-0000-000000000000"

FACILITATOR = {"KIT_ACCOUNT_ID": "123456789012", "KIT_REGION": "ap-southeast-2", "KIT_UNIT": "global",
               "KIT_MODE": "trial", "KIT_STATE_BUCKET": "acme-workshop-state"}


class Codename(unittest.TestCase):
    def test_the_github_user_lowercased(self):
        self.assertEqual(kit.codename({"GITHUB_USER": "Octo-Cat"}), "octo-cat")

    def test_kit_codename_wins_over_the_github_user(self):
        self.assertEqual(kit.codename({"GITHUB_USER": "octocat", "KIT_CODENAME": "team7"}), "team7")

    def test_none_set_gives_nothing(self):
        self.assertEqual(kit.codename({}), "")

    def test_a_name_a_profile_cant_hold_gives_nothing(self):
        for name in ("bad_name", "-leading", "has space", "trailing-"):
            self.assertEqual(kit.codename({"GITHUB_USER": name}), "", name)

    def test_a_long_name_keeps_20_characters_and_a_hash(self):
        self.assertEqual(kit.codename({"GITHUB_USER": LONG_USER}), "a-very-long-github-u-0ccb")

    def test_the_profile_is_gold_and_the_codename(self):
        self.assertEqual(kit.profile({"GITHUB_USER": "octocat"}), "gold-octocat")

    def test_the_longest_profile_fits_the_30_character_rule(self):
        self.assertEqual(len(kit.profile({"GITHUB_USER": LONG_USER})), 30)

    def test_no_codename_gives_no_profile(self):
        self.assertEqual(kit.profile({}), "")


class WithRoot(unittest.TestCase):
    """A fake repository: settings.example files copied from the real ones."""
    real_root = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        for folder in ("1-connect", "2-protect-s3", "2-protect-rds", "proof/lab"):
            os.makedirs(os.path.join(self.root, folder))
            shutil.copy(os.path.join(self.real_root, folder, "settings.example"), os.path.join(self.root, folder))
        self.calls = []

    def path(self, name):
        return os.path.join(self.root, name)

    def read(self, name):
        with open(self.path(name), encoding="utf-8") as file:
            return file.read()

    def write(self, name, text):
        with open(self.path(name), "w", encoding="utf-8") as out:
            out.write(text)

    def run_kit(self, *arguments, env=None, answers=None, signed_in=None, owner=None):
        printed = io.StringIO()
        answers = list(answers or [])

        def run(command, folder):
            self.calls.append((folder, command))
            return 0

        with mock.patch.object(kit, "ROOT", self.root), mock.patch.object(use_s3_state, "ROOT", self.root), \
                contextlib.redirect_stdout(printed):
            code = kit.main(list(arguments), env=env if env is not None else {"GITHUB_USER": "octocat"},
                            run=run, ask=lambda prompt, secret=False: answers.pop(0) if answers else "",
                            signed_in=lambda: signed_in, owns=lambda bucket, account: owner in (None, account))
        return code, printed.getvalue()


class Folder(WithRoot):
    def test_each_target_names_its_folder(self):
        for target, folder in (("connect", "1-connect"), ("s3", "2-protect-s3"), ("ebs", "2-protect-ebs"), ("lab", "proof/lab")):
            code, printed = self.run_kit("folder", target)
            self.assertEqual((code, printed.strip()), (0, folder))

    def test_an_unknown_target_is_refused(self):
        code, _ = self.run_kit("folder", "dynamodb")
        self.assertEqual(code, 2)

    def test_connect_is_refused_on_a_shared_connection(self):
        code, printed = self.run_kit("folder", "connect", env={"KIT_SHARED_CONNECTION": "1"})
        self.assertEqual(code, 1)
        self.assertIn("REFUSED", printed)
        self.assertIn("facilitator", printed)


class Settings(WithRoot):
    def test_protect_settings_are_the_example_with_the_profile_set(self):
        code, printed = self.run_kit("settings", "s3")
        self.assertEqual(code, 0)
        expected = self.read("2-protect-s3/settings.example").replace(
            'name             = "gold"', 'name             = "gold-octocat"')
        self.assertEqual(self.read("2-protect-s3/terraform.tfvars"), expected)
        self.assertIn('name             = "gold-octocat"', printed)

    def test_existing_settings_are_never_overwritten(self):
        self.write("2-protect-s3/terraform.tfvars", "mine\n")
        code, printed = self.run_kit("settings", "s3")
        self.assertEqual(code, 1)
        self.assertEqual(self.read("2-protect-s3/terraform.tfvars"), "mine\n")
        self.assertIn("already", printed)

    def test_no_codename_is_refused(self):
        code, printed = self.run_kit("settings", "s3", env={})
        self.assertEqual(code, 1)
        self.assertIn("GITHUB_USER", printed)
        self.assertFalse(os.path.exists(self.path("2-protect-s3/terraform.tfvars")))

    def test_lab_settings_take_the_account_and_region_from_the_connection(self):
        self.write("1-connect/terraform.tfvars", JOINED_SETTINGS)
        code, _ = self.run_kit("settings", "lab")
        self.assertEqual(code, 0)
        written = self.read("proof/lab/terraform.tfvars")
        self.assertIn('account_id = "123456789012"', written)
        self.assertIn('region     = "ap-southeast-2"', written)
        self.assertIn('profile    = "gold-octocat"', written)
        self.assertNotIn("REPLACE", written)

    def test_lab_settings_before_a_join_are_refused(self):
        code, printed = self.run_kit("settings", "lab")
        self.assertEqual(code, 1)
        self.assertIn("join", printed)

    def test_connect_has_no_workshop_settings(self):
        code, _ = self.run_kit("settings", "connect")
        self.assertEqual(code, 2)


class Join(WithRoot):
    def test_join_writes_the_connections_settings_and_the_state_wiring(self):
        code, printed = self.run_kit("join", env=dict(FACILITATOR, GITHUB_USER="octocat"))
        self.assertEqual(code, 0, printed)
        self.assertEqual(self.read("1-connect/terraform.tfvars"), JOINED_SETTINGS)
        self.assertIn('key          = "clumio/123456789012/ap-southeast-2/workshop/octocat/2-protect-s3/terraform.tfstate"',
                      self.read("2-protect-s3/backend.tf"))
        self.assertEqual(self.read("2-protect-s3/connect-state.auto.tfvars"), CONNECT_LOCAL)
        self.assertEqual(self.read("2-protect-rds/connect-state.auto.tfvars"), CONNECT_LOCAL)
        self.assertFalse(os.path.exists(self.path("1-connect/backend.tf")))
        self.assertFalse(os.path.exists(self.path("1-connect/terraform.tfstate")))

    # The connection was made outside this kit (CloudFormation, the console): no 1-connect state exists.
    # The 2-protect- folders read the same five values from a state file holding outputs only.
    def test_join_writes_the_connection_as_outputs_only(self):
        self.run_kit("join", env=dict(FACILITATOR, GITHUB_USER="octocat"))
        state = json.loads(self.read(".workshop/connect.tfstate"))
        self.assertEqual(state["outputs"]["kit"]["value"], {
            "account_id": "123456789012", "region": "ap-southeast-2", "organizational_unit_id": GLOBAL,
            "unit_context": GLOBAL, "mode": "trial", "workloads": ["s3", "rds", "aurora", "ec2", "ebs"]})
        self.assertEqual(state["resources"], [])

    def test_a_child_unit_is_both_the_unit_and_its_context(self):
        unit = "11111111-2222-3333-4444-555555555555"
        self.run_kit("join", env=dict(FACILITATOR, GITHUB_USER="octocat", KIT_UNIT=unit))
        kit_output = json.loads(self.read(".workshop/connect.tfstate"))["outputs"]["kit"]["value"]
        self.assertEqual((kit_output["organizational_unit_id"], kit_output["unit_context"]), (unit, unit))

    def test_no_bucket_keeps_state_in_the_codespace(self):
        code, printed = self.run_kit("join", env=dict(FACILITATOR, GITHUB_USER="octocat", KIT_STATE_BUCKET=""), owner="111111111111")
        self.assertEqual(code, 0, printed)
        self.assertFalse(os.path.exists(self.path("2-protect-s3/backend.tf")))
        self.assertEqual(self.read("2-protect-s3/connect-state.auto.tfvars"), CONNECT_LOCAL)
        self.assertEqual(self.calls, [])
        self.assertIn("Codespace", printed)

    def test_join_initialises_each_folder_on_the_new_backend(self):
        self.run_kit("join", env=dict(FACILITATOR, GITHUB_USER="octocat"))
        folders = sorted(folder for folder, command in self.calls)
        self.assertEqual(folders, ["2-protect-rds", "2-protect-s3", "proof/lab"])
        for _, command in self.calls:
            self.assertEqual(command, ["terraform", "init", "-input=false", "-reconfigure", "-lockfile=readonly"])

    def test_the_account_comes_from_the_aws_sign_in(self):
        env = {k: v for k, v in FACILITATOR.items() if k != "KIT_ACCOUNT_ID"}
        code, _ = self.run_kit("join", env=dict(env, GITHUB_USER="octocat"), signed_in="123456789012")
        self.assertEqual(code, 0)
        self.assertEqual(self.read("1-connect/terraform.tfvars"), JOINED_SETTINGS)

    def test_a_bucket_another_account_owns_is_refused_and_nothing_is_written(self):
        code, printed = self.run_kit("join", env=dict(FACILITATOR, GITHUB_USER="octocat"), owner="111111111111")
        self.assertEqual(code, 1)
        self.assertIn("acme-workshop-state", printed)
        self.assertIn("123456789012", printed)
        self.assertFalse(os.path.exists(self.path("1-connect/terraform.tfvars")))
        self.assertEqual(self.calls, [])

    def test_missing_values_are_asked_for(self):
        env = {"GITHUB_USER": "octocat"}
        code, _ = self.run_kit("join", env=env, answers=["123456789012", "ap-southeast-2", "global", "trial", "acme-workshop-state"])
        self.assertEqual(code, 0)
        self.assertEqual(self.read("1-connect/terraform.tfvars"), JOINED_SETTINGS)

    def test_no_terminal_to_ask_says_how_and_writes_nothing(self):
        def no_terminal(prompt, secret=False):
            raise EOFError()
        printed = io.StringIO()
        with mock.patch.object(kit, "ROOT", self.root), contextlib.redirect_stdout(printed):
            code = kit.main(["join"], env={"GITHUB_USER": "octocat"}, run=lambda c, f: 0, ask=no_terminal,
                            signed_in=lambda: None, owns=lambda bucket, account: True)
        self.assertEqual(code, 1)
        self.assertIn("KIT_ACCOUNT_ID", printed.getvalue())
        self.assertFalse(os.path.exists(self.path("1-connect/terraform.tfvars")))

    def test_a_value_of_the_wrong_shape_is_refused_and_nothing_is_written(self):
        code, printed = self.run_kit("join", env=dict(FACILITATOR, GITHUB_USER="octocat", KIT_ACCOUNT_ID="12345"))
        self.assertEqual(code, 1)
        self.assertIn("account_id", printed)
        self.assertFalse(os.path.exists(self.path("1-connect/terraform.tfvars")))
        self.assertEqual(self.calls, [])

    def test_no_codename_is_refused(self):
        code, printed = self.run_kit("join", env=dict(FACILITATOR))
        self.assertEqual(code, 1)
        self.assertIn("GITHUB_USER", printed)

    def test_other_connection_settings_are_never_overwritten(self):
        self.write("1-connect/terraform.tfvars", JOINED_SETTINGS.replace("ap-southeast-2", "us-west-2"))
        code, printed = self.run_kit("join", env=dict(FACILITATOR, GITHUB_USER="octocat"))
        self.assertEqual(code, 1)
        self.assertIn("1-connect/terraform.tfvars", printed)
        self.assertEqual(self.calls, [])

    def test_joining_again_with_the_same_values_is_fine(self):
        env = dict(FACILITATOR, GITHUB_USER="octocat")
        self.run_kit("join", env=env)
        code, _ = self.run_kit("join", env=env)
        self.assertEqual(code, 0)


class AwsLogin(WithRoot):
    def test_the_three_values_go_to_the_workshop_profile_readable_only_by_you(self):
        credentials = self.path("aws/credentials")
        os.makedirs(os.path.dirname(credentials))
        self.write("aws/credentials", "[default]\naws_access_key_id = KEEPME\n")
        code, printed = self.run_kit("aws-login", env={"AWS_SHARED_CREDENTIALS_FILE": credentials},
                                     answers=["ASIA-EXAMPLE", "secret-example", "token-example"])
        self.assertEqual(code, 0)
        saved = configparser.ConfigParser()
        saved.read(credentials)
        self.assertEqual(saved["workshop"]["aws_access_key_id"], "ASIA-EXAMPLE")
        self.assertEqual(saved["workshop"]["aws_secret_access_key"], "secret-example")
        self.assertEqual(saved["workshop"]["aws_session_token"], "token-example")
        self.assertEqual(saved["default"]["aws_access_key_id"], "KEEPME")
        self.assertEqual(stat.S_IMODE(os.stat(credentials).st_mode), 0o600)
        self.assertNotIn("secret-example", printed)
        self.assertNotIn("token-example", printed)

    def test_no_terminal_to_ask_writes_nothing(self):
        def no_terminal(prompt, secret=False):
            raise EOFError()
        credentials = self.path("aws/credentials")
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = kit.main(["aws-login"], env={"AWS_SHARED_CREDENTIALS_FILE": credentials}, ask=no_terminal)
        self.assertEqual(code, 1)
        self.assertIn("terminal", printed.getvalue())
        self.assertFalse(os.path.exists(credentials))

    def test_an_empty_answer_writes_nothing(self):
        credentials = self.path("aws/credentials")
        code, _ = self.run_kit("aws-login", env={"AWS_SHARED_CREDENTIALS_FILE": credentials}, answers=["ASIA-EXAMPLE", "", ""])
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(credentials))


if __name__ == "__main__":
    unittest.main()
