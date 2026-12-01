"""status.py in a workshop: two participants, gold-octocat and gold-hubot, on one shared connection.
Each must see only their own profile, and the connection is the facilitator's. The fakes are
test_coverage's, whose answers have the shape of real ones."""
import dataclasses
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import status  # noqa: E402
from test_coverage import ACCOUNT, REGION, UNIT, Lab, bucket, instance  # noqa: E402

ME, THEM = "gold-octocat", "gold-hubot"
RESTORE_ID = "9001"
NOW = "2026-12-02T01:00:00Z"


class SharedLab(Lab):
    def setUp(self):
        super().setUp()
        self.profile = ME
        self.shared = True
        for who in (ME, THEM):
            for workload in ("s3", "ec2"):
                self.clumio.lists["/policies/definitions"].append(
                    {"id": f"pol-{who}-{workload}", "name": f"{who}-{workload}-{ACCOUNT}-{REGION}",
                     "operations": [{"type": "protection_group_backup", "slas": [{"rpo_frequency": {"unit": "days", "value": 1},
                                                                                "retention_duration": {"unit": "days", "value": 30}}]}]})
            self.clumio.lists["/datasources/protection-groups"].append({"id": f"pg-{who}", "name": f"{who}-s3-{ACCOUNT}-{REGION}"})

    def world(self):
        return dataclasses.replace(super().world(), profile=self.profile, shared_connection=self.shared)

    def add_their_bucket(self, who, name, backup=None):
        self.resources.append(bucket(name, who))
        self.clumio.lists["/datasources/protection-groups/s3-assets"].append(
            {"id": f"asset-{name}", "bucket_name": name, "group_id": f"pg-{who}", "is_deleted": False,
             "protection_info": {"policy_id": f"pol-{who}-s3"}, "last_backup_timestamp": backup})
        if backup:
            self.add_bucket_backup(name, backup)

    def add_their_instance(self, who, instance_id, backup=None):
        self.resources.append(instance(instance_id, who))
        self.live_instances.add(instance_id)
        self.clumio.lists["/datasources/aws/ec2-instances"].append(
            {"id": f"id-{instance_id}", "instance_native_id": instance_id, "account_native_id": ACCOUNT, "aws_region": REGION,
             "is_deleted": False, "protection_info": {"policy_id": f"pol-{who}-ec2", "rule_id": f"rule-{who}"},
             "last_backup_timestamp": backup})


class OnlyMine(SharedLab):
    def test_status_lists_only_my_profiles_resources(self):
        self.add_their_bucket(ME, "octocat-docs", backup="2026-12-02T00:10:00Z")
        self.add_their_bucket(THEM, "hubot-docs")
        states, _, _ = self.states()
        self.assertEqual(states, {"octocat-docs": "PROTECTED"})

    def test_their_unfinished_backup_doesnt_stop_my_proof(self):
        self.add_their_instance(ME, "i-0mine", backup="2026-12-02T00:20:00Z")
        self.add_their_instance(THEM, "i-0theirs")
        self.clumio.single[f"/tasks/{RESTORE_ID}"] = (200, {
            "id": RESTORE_ID, "type": "aws_ec2_instance_restore", "status": "completed",
            "start_timestamp": "2026-12-02T00:30:00Z", "end_timestamp": "2026-12-02T00:32:30Z",
            "primary_entity": {"type": "aws_ec2_instance", "value": "i-0mine", "id": "id-i-0mine"}})
        report = status.evidence(self.world(), RESTORE_ID, NOW)
        self.assertEqual([r["name"] for r in report["resources"]], ["i-0mine"])
        self.assertEqual(report["verdict"], "PROVEN", report["gaps"])

    def test_the_report_shows_only_my_policies(self):
        self.add_their_bucket(ME, "octocat-docs", backup="2026-12-02T00:10:00Z")
        report = status.evidence(self.world(), None, NOW)
        self.assertTrue(report["policies"])
        self.assertTrue(all(row["policy"].startswith(ME + "-") for row in report["policies"]))

    def test_their_running_backup_doesnt_block_my_teardown(self):
        self.add_their_instance(ME, "i-0mine")
        self.add_their_instance(THEM, "i-0theirs")
        self.clumio.lists["/tasks"].append({"id": "5001", "status": "in_progress", "primary_entity": {"id": "id-i-0theirs"}})
        self.clumio.lists["/tasks"].append({"id": "5002", "status": "queued", "primary_entity": {"id": "pg-gold-hubot"}})
        state, lines = status.teardown(self.world())
        self.assertEqual(state, "READY", lines)

    def test_my_running_backup_still_blocks_my_teardown(self):
        self.add_their_bucket(ME, "octocat-docs")
        self.clumio.lists["/tasks"].append({"id": "5003", "status": "queued", "primary_entity": {"id": "pg-gold-octocat"}})
        state, _ = status.teardown(self.world())
        self.assertEqual(state, "BLOCKED")

    def test_no_profile_still_sees_everyone(self):
        self.profile = None
        self.add_their_bucket(ME, "octocat-docs")
        self.add_their_bucket(THEM, "hubot-docs")
        states, _, _ = self.states()
        self.assertEqual(set(states), {"octocat-docs", "hubot-docs"})


class SharedConnection(SharedLab):
    def test_teardown_never_names_the_facilitators_connection(self):
        self.applied = ["1-connect", "2-protect-s3"]
        state, lines = status.teardown(self.world())
        self.assertEqual(state, "READY")
        self.assertFalse(any("1-connect" in line and "facilitator" not in line for line in lines), lines)
        self.assertFalse(any("ends protection" in line for line in lines), lines)
        self.assertTrue(any("2-protect-s3" in line for line in lines), lines)

    def test_preflight_passes_a_healthy_connection_in_the_unit_and_says_whose(self):
        state, _, detail = status.check_connection(self.world(), ACCOUNT, REGION, UNIT)
        self.assertEqual(state, "PASS")
        self.assertIn("facilitator", detail)

    def test_preflight_fails_when_nothing_is_connected_and_says_ask(self):
        del self.clumio.single[f"/connections/aws/{ACCOUNT}_{REGION}"]
        state, _, detail = status.check_connection(self.world(), ACCOUNT, REGION, UNIT)
        self.assertEqual(state, "FAIL")
        self.assertIn("facilitator", detail)

    def test_preflight_fails_a_connection_in_another_unit(self):
        state, _, detail = status.check_connection(self.world(), ACCOUNT, REGION, "99999999-2222-3333-4444-555555555555")
        self.assertEqual(state, "FAIL")
        self.assertIn(UNIT, detail)

    def test_preflight_fails_an_unhealthy_connection(self):
        self.clumio.single[f"/connections/aws/{ACCOUNT}_{REGION}"] = (200, {"organizational_unit_id": UNIT, "connection_status": "unhealthy"})
        state, _, _ = status.check_connection(self.world(), ACCOUNT, REGION, UNIT)
        self.assertEqual(state, "FAIL")


if __name__ == "__main__":
    unittest.main()


class Scope(unittest.TestCase):
    """Which profile and connection a run looks at: flags first, then the workshop's environment."""

    def test_nothing_set_looks_at_everything_as_before(self):
        self.assertEqual(status.scope(None, False, {}), (None, False, None))

    def test_the_workshop_environment_names_my_profile(self):
        self.assertEqual(status.scope(None, False, {"KIT_SHARED_CONNECTION": "1", "GITHUB_USER": "OctoCat"}),
                         ("gold-octocat", True, None))

    def test_kit_profile_and_the_flag_win(self):
        env = {"KIT_SHARED_CONNECTION": "1", "GITHUB_USER": "octocat", "KIT_PROFILE": "gold-team7"}
        self.assertEqual(status.scope(None, False, env)[0], "gold-team7")
        self.assertEqual(status.scope("silver", False, env)[0], "silver")

    def test_a_profile_the_kit_cant_name_is_a_problem(self):
        self.assertIn("profile", status.scope("Gold_1", False, {})[2])

    def test_a_shared_connection_with_no_codename_is_a_problem(self):
        self.assertIn("GITHUB_USER", status.scope(None, True, {})[2])
