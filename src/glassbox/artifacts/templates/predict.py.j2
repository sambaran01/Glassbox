"""Chunked inference entrypoint for a Glassbox package."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.csv as csv
import pyarrow.parquet as pq

from preprocessing import cast_feature_frame


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--chunk-rows", type=int, default=100_000)
    args = parser.parse_args()
    if args.chunk_rows < 1:
        parser.error("--chunk-rows must be positive")
    model_path = args.model if args.model.is_file() else args.model / "model.joblib"
    package_root = model_path.resolve().parents[1]
    config = json.loads((package_root / "config" / "config.json").read_text(encoding="utf-8"))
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
        reader = csv.open_csv(args.input, read_options=csv.ReadOptions(block_size=max(args.chunk_rows * 64, 1 << 20)), convert_options=csv.ConvertOptions(include_columns=required if required else None))
        if is_dummy:
            if not reader.schema.names:
                raise SystemExit("Dummy prediction requires a non-empty input")
            reader = csv.open_csv(args.input, read_options=csv.ReadOptions(block_size=max(args.chunk_rows * 64, 1 << 20)), convert_options=csv.ConvertOptions(include_columns=[reader.schema.names[0]]))
            missing = []
        else:
            missing = sorted(set(required) - set(reader.schema.names))
        batches = reader
    else:
        raise SystemExit("Input must be CSV or Parquet")
    if missing:
        raise SystemExit("Missing required columns: " + ", ".join(missing))
    model = joblib.load(model_path)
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
            if config["problem"]["task"] == "binary_classification" and hasattr(model, "predict_proba"):
                probabilities = model.predict_proba(dummy_X)
                classes = np.asarray(model.classes_)
                pos = config["problem"]["positive_class"]
                index = int(np.flatnonzero(classes.astype(str) == str(pos))[0])
                score = probabilities[:, index]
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
        prediction = model.predict(frame)
        result: dict[str, object] = {"prediction": np.asarray(prediction)}
        if config["problem"]["task"] == "binary_classification" and hasattr(model, "predict_proba"):
            probabilities = model.predict_proba(frame)
            classes = np.asarray(model.classes_)
            pos = config["problem"]["positive_class"]
            index = int(np.flatnonzero(classes.astype(str) == str(pos))[0])
            positive_label = classes[index]
            score = probabilities[:, index]
            threshold = config.get("validation_threshold")
            if threshold is not None:
                negative = next(value for value in classes if str(value) != str(pos))
                result["prediction"] = np.where(score >= float(threshold), positive_label, negative)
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
