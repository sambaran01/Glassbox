from __future__ import annotations
import hashlib
import json
from pathlib import Path
from glassbox.provenance.evaluation import verify_evaluation_evidence
from glassbox.reporting.failure_analysis import FailureAnalysisConfig, analyze_model_failures
repo = Path(r"C:\Users\Lenovo\Desktop\Glassbox")
source = repo / ".f1b-real-tasks"
cases = [
    ("binary", "test_f1a_prediction_evidence_b0", "glassbox-binary_classification"),
    ("multiclass", "test_f1a_prediction_evidence_m0", "glassbox-multiclass_classification"),
    ("regression", "test_f1a_prediction_evidence_r0", "glassbox-regression"),
]
out = repo / ".f1c-real-replay-20261020"
results = []
for task_name, fixture_name, home_name in cases:
    home = source / fixture_name / home_name
    manifest_files = list(home.glob("experiments/*/package/metadata/evaluation-evidence.json"))
    if len(manifest_files) != 1:
        raise RuntimeError(f"{task_name}: expected one evidence package, found {len(manifest_files)}")
    evidence_file = manifest_files[0]
    package = evidence_file.parents[1]
    evidence_manifest = json.loads(evidence_file.read_text(encoding="utf-8"))
    package_manifest_sha = hashlib.sha256((package / "manifest.json").read_bytes()).hexdigest()
    dataset = home / "datasets" / evidence_manifest["dataset_fingerprint"] / "data.parquet"
    package_manifest_before = package_manifest_sha
    verified = verify_evaluation_evidence(package, expected_package_manifest_sha256=package_manifest_sha)
    if verified.status != "available" or verified.manifest is None:
        raise RuntimeError(f"{task_name}: evidence unsupported: {verified.reason}")
    report = analyze_model_failures(
        package,
        dataset,
        FailureAnalysisConfig(),
        expected_package_manifest_sha256=package_manifest_sha,
    )
    if not report.verify_hash():
        raise RuntimeError(f"{task_name}: report hash failed verification")
    if hashlib.sha256((package / "manifest.json").read_bytes()).hexdigest() != package_manifest_before:
        raise RuntimeError(f"{task_name}: original package manifest changed")
    report_path = out / f"{task_name}-failure-analysis.json"
    report_path.write_bytes(report.canonical_bytes() + b"\n")
    results.append({
        "task": task_name,
        "experiment_id": report.evidence_identity.experiment_id,
        "training_job_id": verified.manifest.training_job_id,
        "estimator_class": report.evidence_identity.estimator_class,
        "dataset_fingerprint": report.evidence_identity.dataset_fingerprint,
        "schema_fingerprint": report.evidence_identity.schema_fingerprint,
        "approved_plan_sha256": report.evidence_identity.approved_plan_sha256,
        "model_sha256": report.evidence_identity.model_sha256,
        "generated_source_sha256": report.evidence_identity.generated_source_sha256,
        "split_assignments_sha256": report.evidence_identity.split_assignments_sha256,
        "prediction_sha256": report.evidence_identity.prediction_sha256,
        "package_manifest_sha256": report.evidence_identity.package_manifest_sha256,
        "evaluation_manifest_sha256": report.evidence_identity.evaluation_manifest_sha256,
        "heldout_rows": report.global_metrics["evaluation_rows"],
        "cohort_findings": len(report.cohort_findings),
        "representative_failures": len(report.representative_failures),
        "report_hash": report.report_hash,
        "report_file_sha256": hashlib.sha256(report_path.read_bytes()).hexdigest(),
        "report_path": str(report_path),
        "package_manifest_unchanged": True,
        "report_reverification": report.verify_hash(),
    })
summary_path = out / "summary.json"
summary_path.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(summary_path.read_text(encoding="utf-8"))
