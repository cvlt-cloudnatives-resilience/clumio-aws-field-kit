# Workshop

Run the kit as a workshop in GitHub Codespaces. A facilitator connects one AWS account and Region once. Each participant skips step 1, protects any workload under their own profile, restores one resource, and keeps the evidence.

**Not yet seen live.** Everything here is tested offline only (`./check.sh`). The first dry run in a real Codespace settles the build, the credentials' permissions and the timings. Until then, treat each step as a plan.

## How it fits together

```
 Facilitator, once                          Each participant, in their own Codespace
 the shared account connected to Clumio     2-protect-<workload> and proof/lab, under gold-<GitHub user>
 (CloudFormation, the console or this kit)  join writes the connection's account, Region and unit
 the state bucket, clumio-field-kit-state   keeps its own state in the bucket, under workshop/<GitHub user>/
```

- **The profile.** Each participant's profile is `gold-<GitHub user>`, from Codespaces' `GITHUB_USER`. It's the tag value `clumio-profile = gold-<user>`, and the start of each Clumio policy's name, so two participants never select each other's resources. A user name longer than 25 characters keeps its first 20, then a dash and 4 characters of its hash. `KIT_CODENAME` overrides the user name.
- **The connection is the facilitator's, made any way.** A `2-protect-` folder needs only the connection's account, Region, unit, mode and workloads, which it normally reads from `1-connect`'s state. In a workshop, `mise run join` writes them to `.workshop/connect.tfstate`, a state file with those values and nothing else, and points each `2-protect-` folder at it. So a connection made with CloudFormation or in the console works, and no `1-connect` state is needed. Preflight asks Clumio whether that connection is there, healthy and in the unit. `mise run plan connect` and `apply connect` refuse, and `tools/status.py` never offers the connection for teardown.
- **Only your own profile.** `tools/status.py` looks only at your profile, so another participant's backup never blocks your teardown, and their resources never stop your PROVEN.
- **State in the bucket.** If a Codespace is deleted before teardown, the facilitator can still destroy what it made: [Clear what a participant left](#clear-what-a-participant-left).
- **The Codespace.** `.devcontainer/devcontainer.json` installs mise, the tools in `mise.toml`, and runs `terraform init` in every folder from one plugin cache. It sets `MISE_ENV=workshop`, which adds `mise.workshop.toml`.

## Participant

Run every command from the repository's root folder, in the Codespace's terminal. Each step's Expect is the same as in the [README](../README.md#what-to-do): this table names the command.

| Step | Who | Do | Expect |
|---|---|---|---|
| W.1 | Person | Before you open the Codespace: in GitHub, Settings, Codespaces, add the secrets `CLUMIO_API_TOKEN` (your own token) and `CLUMIO_API_BASE_URL`, and give this repository access to both. Then open the repository in a Codespace | The terminal ends with `codename <you>, profile gold-<you>` |
| W.2 | Person | `mise run aws-login`, and paste the three values your facilitator gave you | `PASS  signed in to AWS` |
| W.3 | Anyone | `mise run join`. It asks nothing: the account comes from your AWS sign-in, and the Region, unit, mode and bucket from `mise.workshop.toml` | `Joined <account>/ap-southeast-1 as <you>` |
| W.4 | Anyone | `mise run settings lab`, then set `parts` in `proof/lab/terraform.tfvars` to what you'll try. [The parts](../proof/README.md#the-lab) | Settings written, with your profile |
| W.5 | Anyone | `mise run plan lab` | A plan that adds only the parts you chose |
| STOP | Person | Read the plan. Go, or stop | |
| W.6 | Anyone | `mise run apply lab`, and answer the question | Apply complete |
| W.7 | Anyone | Per workload: `mise run settings <workload>`, then `mise run preflight` | As [step 2.2 and 2.3](../README.md#protect) |
| W.8 | Anyone | `mise run plan <workload>` | As [step 2.4](../README.md#protect) |
| STOP | Person | Read the plan. Go, or stop | |
| W.9 | Anyone | `mise run apply <workload>` | Apply complete |
| W.10 | Anyone | `mise run status` | As [step 3.1](../README.md#prove), for your profile only |
| W.11 | Person | Restore one resource in the Clumio console: [the steps per workload](../3-prove/README.md#2-restore-one) | As [step 3.2](../README.md#prove) |
| W.12 | Anyone | `mise run report <task ID>` | As [step 3.3](../README.md#prove) |

`<workload>` is `s3`, `rds`, `aurora`, `ec2` or `ebs`. Your credentials expire: when a command says your session expired, run `mise run aws-login` again.

### Take your part down

Do this before you delete your Codespace. Restore anything you want to keep first.

| Step | Who | Do | Expect |
|---|---|---|---|
| W.13 | Anyone | `mise run teardown-check` | As [step 4.2](../README.md#take-a-trial-down). It never names the connection |
| W.14 | Anyone | Per workload you applied: `mise run plan-destroy <workload>` | A plan to destroy what that folder added |
| STOP | Person | Read the plan. Go, or stop | |
| W.15 | Anyone | `mise run apply <workload>` | Destroy complete |
| W.16 | Anyone | `mise run plan-destroy lab`, read it, then `mise run apply lab` | Destroy complete |

Never destroy `1-connect`: it's the facilitator's, and every participant's protection runs through it.

## Facilitator

### Before the day

1. **A test account connected to Clumio in `ap-southeast-1`.** An existing connection works, made with Clumio's CloudFormation template, in the console or with this kit. In the Clumio console, check three things: the connection's account and Region, its organizational unit, and that it covers the workloads participants will try (its asset types). The workshop assumes the **Global unit**: for a child unit, participants export `KIT_UNIT=<its ID>` before they join. Every participant's rules count against one unit's limit: 25 in Global, 5 in a child unit ([seen live](operate.md#when-something-goes-wrong), *error_code 107*). S3 adds no rule. RDS, Aurora, EC2 and EBS add one rule each, per participant. With every participant trying all four, 25 rules hold 6 participants. Ask Clumio support to raise the limit, cap the room, or give each participant one or two of those four.
2. **One Clumio user and API token per participant**, with access to that unit. Never share one token.
3. **The state bucket, `clumio-field-kit-state`, in `ap-southeast-1`.** It holds each participant's own state, so you can destroy what a participant left after their Codespace is gone. Create it with versioning on and public access blocked, as [Production](production.md#before-you-start) describes. `mise.workshop.toml` names it, and the Region. A bucket name is global, so create it before anyone else does, and never delete it while a workshop may use it: `mise run join` refuses a bucket that the signed-in account doesn't own. Signed in to the shared account as yourself:

   ```bash
   aws s3api create-bucket --bucket clumio-field-kit-state --region ap-southeast-1 \
     --create-bucket-configuration LocationConstraint=ap-southeast-1
   aws s3api put-bucket-versioning --bucket clumio-field-kit-state --versioning-configuration Status=Enabled
   aws s3api put-public-access-block --bucket clumio-field-kit-state --public-access-block-configuration \
     BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
   ```

   Until it exists, participants can export `KIT_STATE_BUCKET=` (empty) before they join: their state then stays in their Codespace.
4. **No connection yet?** Make one from your own clone, with `mode = "trial"` and every workload: [Prepare](../README.md#prepare) and [Connect](../README.md#connect). Its state can stay on your machine: participants never read it.
5. **Temporary AWS credentials for each participant**, lasting the workshop. Mint them from an IAM user or IAM Identity Center, not from an assumed role: AWS caps a chained role's session at one hour. Because each participant's GitHub user is known before the day, a session tag can carry it, so the credentials can be scoped to that participant's own resources and state keys. The permissions, to be settled in the dry run:
   - the state bucket: `s3:ListBucket`; `s3:GetObject`, `s3:PutObject` and `s3:DeleteObject` under `clumio/<account>/<region>/workshop/`
   - what `tools/status.py` reads: `tag:GetResources`, and EC2's and RDS's describe calls
   - creating and deleting the lab's parts, in the workshop Region only
   - no IAM changes
6. **Hand each participant their temporary credentials.** `mise run join` needs nothing else. Another Region, unit or bucket: participants export `KIT_REGION`, `KIT_UNIT` or `KIT_STATE_BUCKET` before they join. Never commit an account ID to this repository: it's public.
7. **Codespaces prebuilds** for the workshop's branch, in the repository's settings, so a Codespace opens with the tools installed and every folder initialised.

### Clear what a participant left

A participant's state is in the bucket under `clumio/<account>/<region>/workshop/<user>/`, so nothing they made depends on their Codespace. To destroy what one left:

1. Open a Codespace on the workshop's branch, or use a fresh clone with `MISE_ENV=workshop`, signed in to the shared account.
2. Run `KIT_CODENAME=<user> mise run join`. It wires every folder to that participant's keys in the bucket.
3. Run `KIT_CODENAME=<user> mise run teardown-check`, then destroy each folder that holds state, as [Take your part down](#take-your-part-down) does, with `KIT_CODENAME=<user>` in front of each command.

### After the workshop

When every participant's state is empty, the connection can stay for the next workshop. If this kit made it, and you want it gone, take it down from your own clone: [Take a trial down](../README.md#take-a-trial-down). A connection made with CloudFormation comes down the way it was made: delete that stack.
