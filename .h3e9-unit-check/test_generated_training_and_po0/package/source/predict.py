"""Chunked inference entrypoint for a Glassbox package."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pyarrow as pa
import pyarrow.csv as csv
import pyarrow.parquet as pq
from preprocessing import (
    cast_feature_frame,
    decode_class_labels,
    positive_class_code,
)

def _sample_csv_dialect(path: str | Path) -> tuple[str, int, int, float]:
    """Return a delimiter and bounded evidence from consistent record widths."""
    import csv as standard_csv
    from collections import Counter

    source = Path(path)
    delimiters = (",", ";", "\t", "|")
    maximum_records = 256
    candidates: list[tuple[float, int, int, str, int]] = []
    for priority, delimiter in enumerate(delimiters):
        widths: list[int] = []
        try:
            with source.open("r", encoding="utf-8-sig", newline="") as stream:
                reader = standard_csv.reader(stream, delimiter=delimiter, strict=True)
                for row in reader:
                    if row:
                        widths.append(len(row))
                    if len(widths) >= maximum_records:
                        break
        except (OSError, UnicodeDecodeError, standard_csv.Error):
            continue
        if not widths:
            continue
        counts = Counter(widths)
        field_count, consistent_records = counts.most_common(1)[0]
        consistency = consistent_records / len(widths)
        if field_count >= 2 and consistency >= 0.95:
            candidates.append(
                (consistency, field_count, -priority, delimiter, len(widths))
            )
    if candidates:
        consistency, field_count, _, delimiter, sample_records = max(
            candidates, key=lambda candidate: candidate[:3]
        )
        return delimiter, sample_records, field_count, consistency
    return ",", 0, 1, 0.0



def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--chunk-rows", type=int, default=100_000)
    args = parser.parse_args()
    if args.chunk_rows < 1:
        parser.error("--chunk-rows must be positive")
    if args.model.is_file():
        model_path = args.model
    elif (args.model / "model.ubj").is_file():
        model_path = args.model / "model.ubj"
    else:
        model_path = args.model / "model.joblib"
    package_root = model_path.resolve().parents[1]
    config = json.loads((package_root / "config" / "config.json").read_text(encoding="utf-8"))
    manifest_path = package_root / "manifest.json"
    if not manifest_path.is_file():
        raise SystemExit("Package is missing manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_files = manifest.get("files")
    if not isinstance(expected_files, dict):
        raise SystemExit("Package manifest has an invalid files section")
    for relative_name, detail in expected_files.items():
        candidate = (package_root / relative_name).resolve()
        if not candidate.is_relative_to(package_root.resolve()) or not candidate.is_file():
            raise SystemExit("Package manifest references an invalid file")
        file_digest = hashlib.sha256()
        with candidate.open("rb") as package_file:
            for block in iter(lambda: package_file.read(1024 * 1024), b""):
                file_digest.update(block)
        digest = file_digest.hexdigest()
        if candidate.stat().st_size != detail.get("size_bytes") or digest != detail.get("sha256"):
            raise SystemExit("Package integrity verification failed: " + relative_name)
    spec = config["preprocessing"]
    is_dummy = config["model"]["name"] == "dummy"
    required = list(spec["included_columns"])
    if spec["target"] in required:
        required.remove(spec["target"])
    if args.input.suffix.lower() == ".parquet":
        parquet = pq.ParquetFile(args.input, pre_buffer=False)
        if is_dummy:
            if parquet.metadata.num_rows == 0 or not parquet.schema_arrow.names:
                raise SystemExit("Dummy prediction requires a non-empty input")
            batches = parquet.iter_batches(batch_size=args.chunk_rows, columns=[parquet.schema_arrow.names[0]])
            missing = []
        else:
            missing = sorted(set(required) - set(parquet.schema_arrow.names))
            batches = parquet.iter_batches(batch_size=args.chunk_rows, columns=required)
    elif args.input.suffix.lower() == ".csv":
        parse_options = csv.ParseOptions(
            delimiter=_sample_csv_dialect(args.input)[0]
        )
        read_options = csv.ReadOptions(
            block_size=max(args.chunk_rows * 64, 1 << 20)
        )
        reader = csv.open_csv(
            args.input,
            read_options=read_options,
            parse_options=parse_options,
            convert_options=csv.ConvertOptions(
                include_columns=required if required else None
            ),
        )
        if is_dummy:
            if not reader.schema.names:
                raise SystemExit("Dummy prediction requires a non-empty input")
            reader = csv.open_csv(
                args.input,
                read_options=read_options,
                parse_options=parse_options,
                convert_options=csv.ConvertOptions(
                    include_columns=[reader.schema.names[0]]
                ),
            )
            missing = []
        else:
            missing = sorted(set(required) - set(reader.schema.names))
        batches = reader
    else:
        raise SystemExit("Input must be CSV or Parquet")
    if missing:
        raise SystemExit("Missing required columns: " + ", ".join(missing))
    feature_state = None
    restored_feature_pipeline = None
    if (
        config.get("feature_engineering") is not None
        or config.get("cleaning") is not None
    ):

        raise SystemExit("Package feature runtime is unavailable")


        state_path = package_root / "metadata" / "feature-engineering.json"
        if not state_path.is_file():
            raise SystemExit("Package is missing approved feature-engineering state")
        feature_state = json.loads(state_path.read_text(encoding="utf-8"))
        if not verify_feature_state_document(feature_state):
            raise SystemExit("Feature-engineering state integrity check failed")
        if config.get("feature_engineering") is not None:
            approved = FeatureEngineeringConfig.model_validate(
                config["feature_engineering"]
            )
            if feature_state.get("approved_config_identity") != approved.identity:
                raise SystemExit("Package feature state does not match approved config")
        elif feature_state.get("approved_config_identity") is not None:
            raise SystemExit("Package contains an unexpected feature-engineering identity")
        if feature_state.get("dataset_fingerprint") != config.get("dataset_hash"):
            raise SystemExit("Feature state belongs to a different dataset")
        if feature_state.get("schema_fingerprint") != config.get("schema_hash"):
            raise SystemExit("Feature state belongs to a different schema")
        restored_feature_pipeline = FeaturePipeline.from_state_document(
            feature_state["fitted_state"],
            resource_budget=ResourceBudget.model_validate(config["budget"]),
        )
        if (
            restored_feature_pipeline.state_identity
            != feature_state.get("feature_pipeline_state_identity")
        ):
            raise SystemExit("Restored feature state identity differs from package metadata")
        if feature_state.get("cleaning_state") is not None:
            cleaning_config = CleaningConfig.model_validate(config.get("cleaning"))
            if cleaning_config.identity != feature_state.get(
                "cleaning_config_identity"
            ):
                raise SystemExit("Package cleaning config does not match fitted state")
            restored_cleaning = CleaningPipeline.from_state_document(
                feature_state["cleaning_state"]
            )
            if restored_cleaning.state_identity != feature_state.get(
                "cleaning_state_identity"
            ):
                raise SystemExit("Restored cleaning state identity differs from package metadata")
    if config["model"]["name"] == "xgboost":
        import xgboost as xgb

        class XGBoostPredictionAdapter:
            def __init__(self, booster, task):
                self.booster = booster
                self.task = task

            def predict_proba(self, values):
                if self.task != "binary_classification":
                    raise ValueError("probabilities are only available for binary classification")
                scores = np.asarray(
                    self.booster.predict(xgb.DMatrix(values)), dtype=np.float64
                )
                return np.column_stack((1.0 - scores, scores))

            def predict(self, values):
                if self.task == "binary_classification":
                    return (self.predict_proba(values)[:, 1] >= 0.5).astype(np.int64)
                return np.asarray(
                    self.booster.predict(xgb.DMatrix(values)), dtype=np.float64
                )

        booster = xgb.Booster()
        booster.load_model(model_path)
        model = XGBoostPredictionAdapter(booster, config["problem"]["task"])
    else:
        model = joblib.load(model_path)
    incremental_preprocessor = None

    if config.get("training_mode") == "OUT_OF_CORE" and not is_dummy:
        from glassbox.engine.fingerprints import schema_hash
        from glassbox.modeling.incremental import IncrementalPreprocessor
        from glassbox.modeling.preprocessing.spec import PreprocessingSpec

        incremental_state_path = package_root / "metadata" / "incremental-preprocessing.json"
        if not incremental_state_path.is_file():
            raise SystemExit("Package is missing incremental preprocessing state")
        incremental_preprocessor = IncrementalPreprocessor.from_state_document(
            PreprocessingSpec.model_validate(spec),
            json.loads(incremental_state_path.read_text(encoding="utf-8")),
        )
        if incremental_preprocessor.state.dataset_fingerprint != config["dataset_hash"]:
            raise SystemExit("Incremental preprocessing state belongs to another dataset")
        if schema_hash(incremental_preprocessor.state.source_schema) != config["schema_hash"]:
            raise SystemExit("Incremental preprocessing state schema identity mismatch")
        plan_path = package_root / "metadata" / "plan.json"
        package_plan_identity = (
            json.loads(plan_path.read_text(encoding="utf-8")).get("plan_identity")
            if plan_path.is_file()
            else None
        )
        if incremental_preprocessor.state.plan_identity != package_plan_identity:
            raise SystemExit("Incremental preprocessing state plan identity mismatch")

    if feature_state is not None:
        preprocessor = getattr(model, "named_steps", {}).get("preprocessor")
        if preprocessor is None:
            raise SystemExit("Packaged estimator does not contain feature preprocessing")
        if preprocessor.state_identity != feature_state.get(
            "transformation_state_identity"
        ):
            raise SystemExit("Model and feature state identities do not match")
        if list(preprocessor.selected_names) != feature_state.get(
            "selected_feature_names"
        ):
            raise SystemExit("Model selected feature schema differs from feature metadata")
        if preprocessor.state_identity != feature_state.get(
            "transformation_state_identity"
        ):
            raise SystemExit("Model transformation state identity differs from package metadata")
    if is_dummy:
        print("Note: this dummy model requires no input features; input is checked for non-empty rows.")
    output = args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    writer = None
    csv_writer = None
    rows_written = 0
    for batch in batches:
        if is_dummy:
            if batch.num_rows == 0:
                continue
            rows_written += batch.num_rows
            dummy_X = np.zeros((batch.num_rows, 1), dtype=np.float32)
            prediction = model.predict(dummy_X)
            result: dict[str, object] = {"prediction": np.asarray(prediction)}
            if config["problem"]["task"] != "regression":
                result["prediction"] = decode_class_labels(
                    result["prediction"], config["problem"]["classes"]
                )
            if config["problem"]["task"] in {"binary_classification", "multiclass_classification"} and hasattr(model, "predict_proba"):
                probabilities = model.predict_proba(dummy_X)
                for class_index, label in enumerate(config["problem"]["classes"]):
                    result["probability_" + str(label)] = probabilities[:, class_index]
                if config["problem"]["task"] == "binary_classification":
                    index = positive_class_code(config["problem"])
                    score = probabilities[:, index]
                    threshold = config.get("validation_threshold")
                    if threshold is not None:
                        positive_label = config["problem"]["classes"][index]
                        negative = next(
                            value for position, value in enumerate(config["problem"]["classes"])
                            if position != index
                        )
                        result["prediction"] = np.where(
                            score >= float(threshold), positive_label, negative
                        )
                    result["score"] = score
            table = pa.Table.from_pydict(result)
            if output.suffix.lower() == ".parquet":
                if writer is None:
                    writer = pq.ParquetWriter(output, table.schema)
                writer.write_table(table)
            elif output.suffix.lower() == ".csv":
                if csv_writer is None:
                    csv_writer = csv.CSVWriter(output, table.schema)
                csv_writer.write_table(table)
            else:
                raise SystemExit("Output must be CSV or Parquet")
            continue
        frame = cast_feature_frame(batch.to_pandas(), spec)
        rows_written += len(frame)
        model_input = (
            incremental_preprocessor.transform(frame)
            if incremental_preprocessor is not None
            else frame
        )
        prediction = model.predict(model_input)
        result: dict[str, object] = {"prediction": np.asarray(prediction)}
        if config["problem"]["task"] != "regression":
            result["prediction"] = decode_class_labels(
                result["prediction"], config["problem"]["classes"]
            )
        if config["problem"]["task"] in {"binary_classification", "multiclass_classification"} and hasattr(model, "predict_proba"):
            probabilities = model.predict_proba(model_input)
            for class_index, label in enumerate(config["problem"]["classes"]):
                result["probability_" + str(label)] = probabilities[:, class_index]
            if config["problem"]["task"] == "binary_classification":
                index = positive_class_code(config["problem"])
                score = probabilities[:, index]
                threshold = config.get("validation_threshold")
                if threshold is not None:
                    positive_label = config["problem"]["classes"][index]
                    negative = next(
                        value for position, value in enumerate(config["problem"]["classes"])
                        if position != index
                    )
                    result["prediction"] = np.where(
                        score >= float(threshold), positive_label, negative
                    )
                result["score"] = score
        table = pa.Table.from_pydict(result)
        if output.suffix.lower() == ".parquet":
            if writer is None:
                writer = pq.ParquetWriter(output, table.schema)
            writer.write_table(table)
        elif output.suffix.lower() == ".csv":
            if csv_writer is None:
                csv_writer = csv.CSVWriter(output, table.schema)
            csv_writer.write_table(table)
        else:
            raise SystemExit("Output must be CSV or Parquet")
    if writer is not None:
        writer.close()
    if csv_writer is not None:
        csv_writer.close()
    if is_dummy and rows_written == 0:
        raise SystemExit("Dummy prediction requires at least one input row")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
