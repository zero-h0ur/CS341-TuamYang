"""Unit tests for Issue #11 CI/CD and IaC deliverables (Seam A & Seam B)."""

import tempfile
import unittest
from pathlib import Path

from scripts.package_traffy import FILES as TRAFFY_FILES

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class TestStageLambda(unittest.TestCase):
    """Seam A: scripts.stage_lambda.stage_all public interface and .gitignore."""

    def test_stage_all_creates_thaiwater_and_traffy_bundles_cleanly(self):
        import os
        import subprocess
        import sys
        from scripts.stage_lambda import stage_all

        with tempfile.TemporaryDirectory() as tmp:
            stage_root = Path(tmp) / ".aws-sam" / "stage"
            # Pre-populate a stale file to verify idempotency / clean rebuild
            stale_file = stage_root / "thaiwater" / "data" / "stale.json"
            stale_file.parent.mkdir(parents=True, exist_ok=True)
            stale_file.write_text("{}", encoding="utf-8")

            summary = stage_all(root=PROJECT_ROOT, stage_dir=stage_root)

            thaiwater_dir = stage_root / "thaiwater"
            traffy_dir = stage_root / "traffy"
            popnix_dir = stage_root / "popnix"
            self.assertTrue(thaiwater_dir.is_dir())
            self.assertTrue(traffy_dir.is_dir())
            self.assertTrue(popnix_dir.is_dir())

            # ThaiWater bundle must include src/ (including src/validation/), config/, reference/
            self.assertTrue((thaiwater_dir / "src" / "ingest_thaiwater.py").is_file())
            self.assertTrue((thaiwater_dir / "src" / "validation" / "pipeline.py").is_file())
            self.assertTrue((thaiwater_dir / "src" / "validation" / "rules.py").is_file())
            self.assertTrue((thaiwater_dir / "config" / "config.py").is_file())
            self.assertTrue((thaiwater_dir / "reference" / "stations_water.json").is_file())
            self.assertTrue((thaiwater_dir / "reference" / "stations_rain.json").is_file())

            # Traffy bundle must contain the exact FILES from scripts.package_traffy
            staged_traffy_files = sorted(
                p.relative_to(traffy_dir).as_posix()
                for p in traffy_dir.rglob("*")
                if p.is_file()
            )
            self.assertEqual(staged_traffy_files, sorted(TRAFFY_FILES))

            # POPNIX bundle must contain the exact transitive closure required by src.ingest_popnix
            expected_popnix_files = [
                "config/__init__.py",
                "config/config.py",
                "config/popnix.py",
                "src/__init__.py",
                "src/ingest_popnix.py",
                "src/popnix_client.py",
                "src/storage.py",
                "src/utils/__init__.py",
                "src/utils/logger.py",
            ]
            staged_popnix_files = sorted(
                p.relative_to(popnix_dir).as_posix()
                for p in popnix_dir.rglob("*")
                if p.is_file()
            )
            self.assertEqual(staged_popnix_files, expected_popnix_files)

            # Forbidden paths/artifacts must never appear in any bundle produced by stage_all
            forbidden_top_dirs = {"data", ".git", "evidence", "tests", "docs", "dist"}
            for bundle_dir in (thaiwater_dir, traffy_dir, popnix_dir):
                top_names = {p.name for p in bundle_dir.iterdir()}
                self.assertTrue(
                    top_names.isdisjoint(forbidden_top_dirs),
                    f"Forbidden directory found in {bundle_dir}: {top_names & forbidden_top_dirs}",
                )
                for path in bundle_dir.rglob("*"):
                    self.assertNotEqual(path.name, ".env")
                    self.assertNotEqual(path.name, "__pycache__")
                    self.assertNotIn(path.suffix, {".pyc", ".pyo"})

            # Verify src.ingest_popnix.lambda_handler imports cleanly from isolated staged bundle
            env = {
                k: v for k, v in os.environ.items() if k != "PYTHONPATH"
            }
            env["AWS_LAMBDA_FUNCTION_NAME"] = "tuamyang-prod-ingest-popnix"
            proc = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-X",
                    "utf8",
                    "-I",
                    "-c",
                    "import sys; sys.path.insert(0, '.'); "
                    "from src.ingest_popnix import lambda_handler; "
                    "assert callable(lambda_handler)",
                ],
                cwd=str(popnix_dir),
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"Isolated import from staged popnix bundle failed:\n{proc.stderr}",
            )

            self.assertIn("thaiwater", summary)
            self.assertIn("traffy", summary)
            self.assertIn("popnix", summary)

    def test_gitignore_excludes_aws_sam_directory(self):
        gitignore_text = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
        lines = [line.strip() for line in gitignore_text.splitlines()]
        self.assertIn(".aws-sam/", lines)


class TestSamTemplateContract(unittest.TestCase):
    """Seam B (5.2): template.yaml contract with Issue #11 and docs/orchestration_validation.md."""

    def setUp(self):
        self.template_path = PROJECT_ROOT / "template.yaml"
        self.assertTrue(self.template_path.is_file(), "template.yaml must exist")
        self.text = self.template_path.read_text(encoding="utf-8")

    def test_required_parameters_and_conditions_match_orchestration_validation_doc(self):
        required_params = (
            "Stage:",
            "DataBucketName:",
            "CreateDataBucket:",
            "ExistingRoleName:",
            "EnableTraffyHourly:",
            "EnableStateMachine:",
        )
        for param in required_params:
            self.assertIn(param, self.text, f"Missing parameter {param}")

        required_conditions = (
            "ShouldCreateDataBucket:",
            "HasCustomDataBucketName:",
            "UseExistingRole:",
            "CreateCustomRoles:",
            "ShouldEnableTraffyHourly:",
            "HasStateMachineDefinition:",
            "CreatePipelineRoles:",
        )
        for cond in required_conditions:
            self.assertIn(cond, self.text, f"Missing condition {cond}")

    def test_required_resources_and_normalized_names_present(self):
        required_resources = (
            "DataBucket:",
            "IngestThaiWaterFunction:",
            "IngestThaiWaterFunctionLogGroup:",
            "IngestThaiWaterFunctionRole:",
            "IngestTraffyFunction:",
            "IngestTraffyFunctionLogGroup:",
            "IngestTraffyFunctionRole:",
            "IngestPopnixFunction:",
            "IngestPopnixFunctionLogGroup:",
            "IngestPopnixFunctionRole:",
            "PipelineStepFunction:",
            "PipelineStepFunctionLogGroup:",
            "PipelineStateMachine:",
            "PipelineIncomingRule:",
            "PipelineStepFunctionRole:",
            "PipelineStateMachineRole:",
            "StateMachineEventBridgeRole:",
        )
        for res in required_resources:
            self.assertIn(res, self.text, f"Missing resource {res}")

        normalized_names = (
            "tuamyang-${Stage}-data-${AWS::AccountId}",
            "tuamyang-${Stage}-ingest-thaiwater",
            "tuamyang-${Stage}-ingest-traffy",
            "tuamyang-${Stage}-ingest-popnix",
            "tuamyang-${Stage}-pipeline-step",
            "tuamyang-${Stage}-pipeline",
            "tuamyang-${Stage}-thaiwater-waterlevel-15min",
            "tuamyang-${Stage}-thaiwater-rain-1hr",
            "tuamyang-${Stage}-traffy-daily",
            "tuamyang-${Stage}-traffy-hourly",
            "tuamyang-${Stage}-popnix-daily",
            "tuamyang-${Stage}-pipeline-incoming",
        )
        for name in normalized_names:
            self.assertIn(name, self.text, f"Missing normalized resource name {name}")

        # Verify EventBridge notification on S3 DataBucket and no ScheduleV2
        self.assertIn("EventBridgeEnabled: true", self.text)
        self.assertNotIn("ScheduleV2", self.text)
        # Verify no hardcoded 12-digit AWS account IDs
        import re
        self.assertIsNone(re.search(r"\b\d{12}\b", self.text))

    def _extract_resource_block(self, logical_id: str) -> str:
        import re

        pattern = re.compile(
            rf"^  {re.escape(logical_id)}:\r?\n((?:    .*\r?\n|[ \t]*\r?\n)*)",
            re.MULTILINE,
        )
        matches = pattern.findall(self.text)
        self.assertEqual(
            len(matches), 1, f"Expected exactly 1 resource block for {logical_id}, got {len(matches)}"
        )
        return pattern.search(self.text).group(0)

    def test_ingest_popnix_function_schedule_and_least_privilege_iam_contract(self):
        fn_block = self._extract_resource_block("IngestPopnixFunction")
        self.assertIn("FunctionName: !Sub tuamyang-${Stage}-ingest-popnix", fn_block)
        self.assertIn("Handler: src.ingest_popnix.lambda_handler", fn_block)
        self.assertIn("CodeUri: .aws-sam/stage/popnix/", fn_block)
        self.assertIn("Runtime: python3.12", fn_block)
        self.assertIn("Timeout: 300", fn_block)
        self.assertIn("MemorySize: 256", fn_block)
        self.assertIn("STORAGE_BACKEND: s3", fn_block)
        self.assertIn("UseExistingRole", fn_block)
        self.assertIn("!GetAtt IngestPopnixFunctionRole.Arn", fn_block)
        self.assertIn("Name: !Sub tuamyang-${Stage}-popnix-daily", fn_block)
        self.assertIn("Schedule: cron(30 17 * * ? *)", fn_block)
        self.assertIn("State: ENABLED", fn_block)
        self.assertIn('Input: \'{"dataset":"all","storage_backend":"s3"}\'', fn_block)

        log_block = self._extract_resource_block("IngestPopnixFunctionLogGroup")
        self.assertIn("LogGroupName: !Sub /aws/lambda/tuamyang-${Stage}-ingest-popnix", log_block)
        self.assertIn("RetentionInDays: 30", log_block)

        role_block = self._extract_resource_block("IngestPopnixFunctionRole")
        self.assertIn("Condition: CreateCustomRoles", role_block)
        self.assertNotIn("RoleName:", role_block)
        self.assertIn("s3:ListBucket", role_block)
        self.assertIn("s3:prefix", role_block)
        self.assertIn("s3:GetObject", role_block)
        self.assertIn("s3:PutObject", role_block)
        self.assertIn("arn:aws:s3:::${Bucket}/raw/popnix/*", role_block)
        self.assertIn("arn:aws:s3:::${Bucket}/incoming/popnix/*", role_block)

        # Must NEVER grant broad bucket-wide prefixes or other pipeline zones
        for forbidden_scope in (
            "arn:aws:s3:::${Bucket}/incoming/*",
            "arn:aws:s3:::${Bucket}/raw/*",
            "arn:aws:s3:::${Bucket}/checkpoints/*",
            "arn:aws:s3:::${Bucket}/staged/*",
            "arn:aws:s3:::${Bucket}/processed/*",
            "arn:aws:s3:::${Bucket}/trusted/*",
            "arn:aws:s3:::${Bucket}/quarantine/*",
        ):
            self.assertNotIn(
                forbidden_scope,
                role_block,
                f"IngestPopnixFunctionRole must not grant access to {forbidden_scope}",
            )

        # Outputs & untouched pipeline incoming trigger
        self.assertIn("IngestPopnixFunctionArn:", self.text)
        rule_block = self._extract_resource_block("PipelineIncomingRule")
        self.assertIn("key: [{prefix: incoming/}]", rule_block)


class TestSamConfigContract(unittest.TestCase):
    """Seam B (5.3): samconfig.toml contract for dev (Learner Lab) and prod."""

    def test_samconfig_dev_and_prod_environments(self):
        import tomllib

        config_path = PROJECT_ROOT / "samconfig.toml"
        self.assertTrue(config_path.is_file(), "samconfig.toml must exist")
        data = tomllib.loads(config_path.read_text(encoding="utf-8"))

        dev_params = data["dev"]["deploy"]["parameters"]
        self.assertEqual(dev_params["stack_name"], "tuamyang-dev")
        self.assertEqual(dev_params["region"], "us-east-1")
        self.assertEqual(dev_params["capabilities"], "CAPABILITY_IAM")
        self.assertIn('Stage="dev"', dev_params["parameter_overrides"])
        self.assertIn('ExistingRoleName="LabRole"', dev_params["parameter_overrides"])
        self.assertIn('CreateDataBucket="true"', dev_params["parameter_overrides"])
        self.assertIn('EnableStateMachine="true"', dev_params["parameter_overrides"])

        prod_params = data["prod"]["deploy"]["parameters"]
        self.assertEqual(prod_params["stack_name"], "tuamyang-prod")
        self.assertEqual(prod_params["region"], "ap-southeast-1")
        self.assertEqual(prod_params["capabilities"], "CAPABILITY_IAM")
        self.assertIn('Stage="prod"', prod_params["parameter_overrides"])
        self.assertIn('ExistingRoleName=""', prod_params["parameter_overrides"])
        self.assertIn('CreateDataBucket="true"', prod_params["parameter_overrides"])
        self.assertIn('EnableStateMachine="true"', prod_params["parameter_overrides"])


class TestBootstrapOidcContract(unittest.TestCase):
    """Seam B (5.4): infrastructure/bootstrap/github-oidc.yaml contract."""

    def test_bootstrap_template_roles_trust_and_permissions(self):
        import re

        oidc_path = PROJECT_ROOT / "infrastructure" / "bootstrap" / "github-oidc.yaml"
        self.assertTrue(oidc_path.is_file(), "infrastructure/bootstrap/github-oidc.yaml must exist")
        text = oidc_path.read_text(encoding="utf-8")

        for param in ("CreateOidcProvider:", "GitHubOrg:", "GitHubRepo:"):
            self.assertIn(param, text)

        for resource in ("TuamYangGitHubDeployerRole:", "TuamYangCfnExecutionRole:"):
            self.assertIn(resource, text)

        # Verify OIDC trust policy subjects and audience
        self.assertIn("token.actions.githubusercontent.com:aud", text)
        self.assertIn("sts.amazonaws.com", text)
        self.assertIn("token.actions.githubusercontent.com:sub", text)
        self.assertIn("environment:production", text)

        # Verify required permissions on TuamYangCfnExecutionRole for Issue #1 (PR #12)
        for action in (
            "states:*",
            "events:PutRule",
            "events:PutTargets",
            "events:DeleteRule",
            "events:RemoveTargets",
            "events:DescribeRule",
            "iam:CreateRole",
            "iam:DeleteRole",
            "iam:PutRolePolicy",
            "iam:DeleteRolePolicy",
            "iam:AttachRolePolicy",
            "iam:DetachRolePolicy",
            "iam:PassRole",
        ):
            self.assertIn(action, text, f"Missing required IAM permission {action}")

        # Verify required Outputs
        self.assertIn("DeployerRoleArn:", text)
        self.assertIn("CfnExecutionRoleArn:", text)

        # Verify no hardcoded 12-digit AWS account IDs
        self.assertIsNone(re.search(r"\b\d{12}\b", text))


class TestCiWorkflowContract(unittest.TestCase):
    """Seam B (5.5): .github/workflows/ci.yml contract and test_traffy.yml deduplication."""

    def test_ci_workflow_has_ci_job_and_required_steps_without_aws_deploy(self):
        ci_path = PROJECT_ROOT / ".github" / "workflows" / "ci.yml"
        self.assertTrue(ci_path.is_file(), ".github/workflows/ci.yml must exist")
        text = ci_path.read_text(encoding="utf-8")

        self.assertIn("pull_request:", text)
        self.assertIn("push:", text)
        self.assertIn("\n  ci:\n", text)
        self.assertIn("python -X utf8 -m unittest discover -s tests -v", text)
        self.assertIn("./tests/test_deploy_traffy.ps1", text)
        self.assertIn("python -X utf8 -m scripts.package_traffy", text)
        self.assertIn("python -X utf8 scripts/stage_lambda.py", text)
        self.assertIn(".aws-sam/stage/popnix/data", text)
        self.assertIn("sam validate", text)
        self.assertIn("sam build", text)

        # Hard rules: never deploy in CI
        self.assertNotIn("sam deploy", text)
        self.assertNotIn("--config-env", text)

    def test_traffy_workflow_does_not_duplicate_pull_request_trigger(self):
        traffy_wf = (PROJECT_ROOT / ".github" / "workflows" / "test_traffy.yml").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("pull_request:", traffy_wf)


class TestCdProdWorkflowContract(unittest.TestCase):
    """Seam B (5.6): .github/workflows/cd-prod.yml contract and hard safety rules."""

    def test_cd_prod_workflow_triggers_oidc_and_smoke_checks(self):
        import re

        cd_path = PROJECT_ROOT / ".github" / "workflows" / "cd-prod.yml"
        self.assertTrue(cd_path.is_file(), ".github/workflows/cd-prod.yml must exist")
        text = cd_path.read_text(encoding="utf-8")

        # Triggers & paths
        self.assertIn("push:", text)
        self.assertIn("workflow_dispatch:", text)
        self.assertNotIn("pull_request:", text)
        for path_filter in (
            "template.yaml",
            "samconfig.toml",
            "src/**",
            "config/**",
            "reference/**",
            "scripts/stage_lambda.py",
            "statemachine/**",
            ".github/workflows/cd-prod.yml",
        ):
            self.assertIn(path_filter, text, f"Missing path filter {path_filter}")

        # Permissions, Concurrency, Environment
        self.assertIn("id-token: write", text)
        self.assertIn("contents: read", text)
        self.assertIn("group: deploy-prod", text)
        self.assertIn("cancel-in-progress: false", text)
        self.assertIn("deploy-prod:", text)
        self.assertIn("environment: production", text)

        # OIDC + SAM Deploy + Smoke verification
        self.assertIn("vars.AWS_DEPLOYER_ROLE_ARN", text)
        self.assertIn("vars.AWS_CFN_EXECUTION_ROLE_ARN", text)
        self.assertIn("ap-southeast-1", text)
        self.assertIn("python -X utf8 scripts/stage_lambda.py", text)
        self.assertIn("sam deploy", text)
        self.assertIn("--config-env prod", text)
        self.assertIn("--no-confirm-changeset", text)
        self.assertIn("--no-fail-on-empty-changeset", text)
        self.assertIn("--invocation-type DryRun", text)
        self.assertIn("tuamyang-prod-ingest-popnix", text)
        self.assertIn("tuamyang-prod-popnix-daily", text)
        self.assertIn("ENABLED", text)

        # Hard safety rules
        self.assertNotIn("--config-env dev", text)
        self.assertNotIn("delete-stack", text)
        self.assertNotIn("s3 rm", text)
        self.assertNotIn("s3 rb", text)
        self.assertNotIn("backfill", text.lower())
        self.assertIsNone(re.search(r"\b\d{12}\b", text))

    def test_no_workflow_deploys_to_dev(self):
        wf_dir = PROJECT_ROOT / ".github" / "workflows"
        for wf in wf_dir.glob("*.yml"):
            content = wf.read_text(encoding="utf-8")
            self.assertNotIn("--config-env dev", content, f"{wf.name} must not deploy to dev")
            if wf.name != "cd-prod.yml":
                self.assertNotIn(
                    "--config-env prod", content, f"{wf.name} must not deploy to prod"
                )


class TestCicdDocsContract(unittest.TestCase):
    """Seam B (5.7): docs/cicd_setup.md, docs/cicd_team_guide.md, and README.md links."""

    def test_docs_exist_have_no_draft_badge_and_are_linked_from_readme(self):
        import re

        setup_doc = PROJECT_ROOT / "docs" / "cicd_setup.md"
        team_doc = PROJECT_ROOT / "docs" / "cicd_team_guide.md"
        readme = PROJECT_ROOT / "README.md"

        self.assertTrue(setup_doc.is_file(), "docs/cicd_setup.md must exist")
        self.assertTrue(team_doc.is_file(), "docs/cicd_team_guide.md must exist")

        setup_text = setup_doc.read_text(encoding="utf-8")
        team_text = team_doc.read_text(encoding="utf-8")
        readme_text = readme.read_text(encoding="utf-8")

        # Must not contain Draft badge or hardcoded 12-digit AWS account IDs
        for name, content in (("cicd_setup.md", setup_text), ("cicd_team_guide.md", team_text)):
            self.assertNotIn("DRAFT", content.upper(), f"{name} must not have a Draft marker")
            self.assertIsNone(
                re.search(r"\b\d{12}\b", content), f"{name} must not hardcode AWS account ID"
            )

        # Verify key topics in cicd_setup.md
        for term in (
            "TuamYangGitHubDeployerRole",
            "TuamYangCfnExecutionRole",
            "AWS_DEPLOYER_ROLE_ARN",
            "AWS_CFN_EXECUTION_ROLE_ARN",
            "CreateOidcProvider=false",
            "tuamyang-prod-ingest-popnix",
            "cicd_team_guide.md",
        ):
            self.assertIn(term, setup_text, f"cicd_setup.md missing {term}")

        # Verify key topics in cicd_team_guide.md
        for term in (
            "sam deploy --config-env dev",
            "sam deploy --config-env prod",
            "CreateDataBucket=false",
            "PhurinKaewpuangsek",
            "zero-h0ur",
            "cicd_setup.md",
            "tuamyang-dev-ingest-popnix",
            "tuamyang-prod-ingest-popnix",
            "popnix-daily",
            ".aws-sam/stage/popnix/",
            "2026-10-03",
            "2026-09-29",
        ):
            self.assertIn(term, team_text, f"cicd_team_guide.md missing {term}")

        # Verify README.md links both documents
        self.assertIn("docs/cicd_setup.md", readme_text)
        self.assertIn("docs/cicd_team_guide.md", readme_text)


class TestPopnixProdBackfillInvoker(unittest.TestCase):
    """Seam 4: scripts.invoke_popnix_backfill.invoke_popnix_backfill public runner."""

    def _make_fake_lambda(self, fail_dates=None):
        import io
        import json

        fail_dates = set(fail_dates or ())
        calls = []

        class FakeLambdaClient:
            def invoke(self, **kwargs):
                calls.append(kwargs)
                payload = json.loads(kwargs["Payload"].decode("utf-8"))
                day = payload["date"]
                if day in fail_dates:
                    err_body = {"errorMessage": f"Simulated POPNIX failure on {day}"}
                    return {
                        "StatusCode": 200,
                        "FunctionError": "Unhandled",
                        "Payload": io.BytesIO(json.dumps(err_body).encode("utf-8")),
                    }
                ymd = day.replace("-", "")
                out_body = {
                    "days": 1,
                    "success": 2,
                    "skipped": 0,
                    "failed": 0,
                    "window": f"{day}..{day}",
                    "batches": [
                        {
                            "dataset": "popnix_roads",
                            "service_date_bkk": day,
                            "status": "SUCCESS",
                            "batch_id": f"pn-ro-{ymd}-aaaaaa",
                            "record_count": 120,
                        },
                        {
                            "dataset": "popnix_rain",
                            "service_date_bkk": day,
                            "status": "SUCCESS",
                            "batch_id": f"pn-ra-{ymd}-bbbbbb",
                            "record_count": 3000,
                        },
                    ],
                }
                return {
                    "StatusCode": 200,
                    "Payload": io.BytesIO(json.dumps(out_body).encode("utf-8")),
                }

        return FakeLambdaClient(), calls

    def test_single_demo_day_invokes_lambda_and_verifies_step_functions(self):
        import json
        from datetime import datetime, timezone
        from scripts.invoke_popnix_backfill import invoke_popnix_backfill

        fake_lambda, calls = self._make_fake_lambda()
        sm_arn = "arn:aws:states:ap-southeast-1:111122223333:stateMachine:tuamyang-prod-pipeline"
        exec_ro = "arn:aws:states:ap-southeast-1:111122223333:execution:tuamyang-prod-pipeline:exec-ro"
        exec_ra = "arn:aws:states:ap-southeast-1:111122223333:execution:tuamyang-prod-pipeline:exec-ra"

        class FakeSfnClient:
            def get_paginator(self, op_name):
                assert op_name == "list_state_machines"

                class Paginator:
                    def paginate(self_inner):
                        return [{"stateMachines": [{"name": "tuamyang-prod-pipeline", "stateMachineArn": sm_arn}]}]

                return Paginator()

            def list_executions(self, **kwargs):
                assert kwargs["stateMachineArn"] == sm_arn
                return {
                    "executions": [
                        {"executionArn": exec_ro, "status": "SUCCEEDED"},
                        {"executionArn": exec_ra, "status": "SUCCEEDED"},
                    ]
                }

            def describe_execution(self, executionArn):
                if executionArn == exec_ro:
                    return {
                        "executionArn": exec_ro,
                        "status": "SUCCEEDED",
                        "input": json.dumps(
                            {"detail": {"object": {"key": "incoming/popnix/dt=2026-10-03/popnix_roads_pn-ro-20261003-aaaaaa.json"}}}
                        ),
                    }
                return {
                    "executionArn": exec_ra,
                    "status": "SUCCEEDED",
                    "input": json.dumps(
                        {"detail": {"object": {"key": "incoming/popnix/dt=2026-10-03/popnix_rain_pn-ra-20261003-bbbbbb.json"}}}
                    ),
                }

        fixed_now = datetime(2026, 11, 28, 13, 30, 0, tzinfo=timezone.utc)  # 20:30 BKK on 2026-11-28
        summary = invoke_popnix_backfill(
            start_date="2026-10-03",
            end_date="2026-10-03",
            verify_sfn=True,
            lambda_client=fake_lambda,
            sfn_client=FakeSfnClient(),
            now_fn=lambda: fixed_now,
            sleep_fn=lambda _: None,
        )

        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["FunctionName"], "tuamyang-prod-ingest-popnix")
        self.assertEqual(calls[0]["InvocationType"], "RequestResponse")
        sent = json.loads(calls[0]["Payload"].decode("utf-8"))
        self.assertEqual(sent, {"date": "2026-10-03", "dataset": "all"})

        self.assertEqual(summary["invoked_days"], 1)
        self.assertEqual(summary["succeeded_days"], 1)
        self.assertEqual(summary["failed_days"], 0)
        self.assertEqual(len(summary["sfn_executions"]), 2)
        self.assertTrue(all(e["status"] == "SUCCEEDED" for e in summary["sfn_executions"]))

    def test_range_defers_open_bangkok_today_and_rejects_pre_popnix_dates(self):
        from datetime import datetime, timezone
        from scripts.invoke_popnix_backfill import invoke_popnix_backfill

        fake_lambda, calls = self._make_fake_lambda(fail_dates={"2026-11-26"})
        # 2026-11-28 20:30 BKK -> 2026-11-28 is still open in Bangkok!
        fixed_now = datetime(2026, 11, 28, 13, 30, 0, tzinfo=timezone.utc)

        with self.assertRaises(ValueError):
            invoke_popnix_backfill(
                start_date="2026-09-28",
                end_date="2026-09-30",
                lambda_client=fake_lambda,
                now_fn=lambda: fixed_now,
            )
        self.assertEqual(len(calls), 0)

        summary = invoke_popnix_backfill(
            start_date="2026-11-26",
            end_date="2026-11-28",
            lambda_client=fake_lambda,
            now_fn=lambda: fixed_now,
        )
        # 2026-11-26 (failed) and 2026-11-27 (succeeded) invoked; 2026-11-28 deferred as open day
        self.assertEqual(summary["requested_days"], 3)
        self.assertEqual(summary["invoked_days"], 2)
        self.assertEqual(summary["succeeded_days"], 1)
        self.assertEqual(summary["failed_days"], 1)
        self.assertEqual(summary["deferred_open_days"], ["2026-11-28"])

    def test_verify_sfn_marks_missing_execution_as_not_found(self):
        from datetime import datetime, timezone
        from scripts.invoke_popnix_backfill import invoke_popnix_backfill

        fake_lambda, _ = self._make_fake_lambda()
        sm_arn = "arn:aws:states:ap-southeast-1:111122223333:stateMachine:tuamyang-prod-pipeline"

        class EmptySfnClient:
            def get_paginator(self, op_name):
                class Paginator:
                    def paginate(self_inner):
                        return [{"stateMachines": [{"name": "tuamyang-prod-pipeline", "stateMachineArn": sm_arn}]}]

                return Paginator()

            def list_executions(self, **kwargs):
                return {"executions": []}

        fixed_now = datetime(2026, 11, 28, 13, 30, 0, tzinfo=timezone.utc)
        summary = invoke_popnix_backfill(
            start_date="2026-10-03",
            end_date="2026-10-03",
            verify_sfn=True,
            sfn_wait_timeout_sec=0.0,
            lambda_client=fake_lambda,
            sfn_client=EmptySfnClient(),
            now_fn=lambda: fixed_now,
            sleep_fn=lambda _: None,
        )
        self.assertEqual(len(summary["sfn_executions"]), 2)
        self.assertEqual([e["status"] for e in summary["sfn_executions"]], ["NOT_FOUND", "NOT_FOUND"])


if __name__ == "__main__":
    unittest.main()

