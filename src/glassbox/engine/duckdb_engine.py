"""DuckDB implementation of the Glassbox data-engine protocol."""

from pathlib import Path
from typing import Any

import duckdb
import pyarrow

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import (
    DataError,
    DuckDBFailureError,
    GlassboxError,
    InvalidColumnError,
    MemoryLimitError,
    MissingFileError,
)
from glassbox.core.settings import Settings
from glassbox.engine.identifiers import quote_identifier
from glassbox.engine.types import AggSpec, DatasetRef, DuplicateCount


class DuckDBEngine:
    """Own a configured DuckDB connection for local Parquet scans."""

    def __init__(
        self,
        budget: ResourceBudget,
        temp_directory: Path,
        *,
        settings: Settings | None = None,
    ) -> None:
        config = settings or Settings()
        effective_memory_gb = budget.memory_gb * config.duckdb_memory_fraction
        try:
            self._connection = duckdb.connect(
                database=":memory:",
                config={
                    "memory_limit": f"{effective_memory_gb}GB",
                    "threads": str(budget.threads),
                    "temp_directory": str(temp_directory),
                },
            )
        except duckdb.Error as exc:
            raise DuckDBFailureError("Could not initialize DuckDB") from exc

    def __enter__(self) -> "DuckDBEngine":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the owned DuckDB connection."""
        self._connection.close()

    @property
    def connection(self) -> duckdb.DuckDBPyConnection:
        """Expose the owned connection for ingestion-only COPY operations."""
        return self._connection

    def convert_csv_to_parquet(
        self,
        src: Path,
        dst: Path,
        *,
        lenient: bool = False,
        all_varchar: bool = False,
    ) -> bool:
        """Stream CSV to Parquet; return whether a VARCHAR fallback was used.

        This public ingestion operation intentionally sits beyond DataEngine's
        read-only protocol. Source paths are bound values; the COPY destination
        is emitted as a SQL string literal with embedded quotes escaped.
        """
        source = str(src.absolute())
        destination = "'" + str(dst.absolute()).replace("'", "''") + "'"
        ignore_errors = "true" if lenient else "false"

        def copy(varchar: bool) -> None:
            varchar_option = ", all_varchar=true" if varchar else ""
            sql = (
                "COPY (SELECT * FROM read_csv(?, auto_detect=true, "
                "header=true, delim=',', "
                "sample_size=100000, strict_mode=true, ignore_errors="
                + ignore_errors
                + varchar_option
                + ")) TO "
                + destination
                + " (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 131072)"
            )
            try:
                self._connection.execute(sql, [source])
            except duckdb.Error as exc:
                raise DataError(str(exc)) from exc

        if all_varchar:
            copy(True)
            return True
        try:
            copy(False)
            return False
        except DataError as exc:
            detail = str(exc).lower()
            if "convert string" not in detail and "conversion error" not in detail:
                raise
            # A later value can disagree with DuckDB's sampled type inference.
            # All-column VARCHAR is a bounded-memory fallback when columns are
            # not reliably identifiable from the engine error text.
            copy(True)
            return True

    def schema(self, ds: DatasetRef) -> list[tuple[str, str]]:
        """Return Parquet column names and DuckDB logical types."""
        result = self._execute(
            "DESCRIBE SELECT * FROM read_parquet(?)", [str(ds.path)], ds
        )
        return [(str(row[0]), str(row[1])) for row in result.fetchall()]

    def row_count(self, ds: DatasetRef) -> int:
        """Count rows without materializing the dataset."""
        result = self._execute(
            "SELECT COUNT(*) FROM read_parquet(?)", [str(ds.path)], ds
        )
        return int(result.fetchone()[0])

    def aggregate(
        self,
        ds: DatasetRef,
        specs: list[AggSpec],
        group_by: list[str] | None = None,
    ) -> pyarrow.Table:
        """Compute allow-listed aggregate expressions and optional groups."""
        group_columns = group_by or []
        self._validate_columns(
            ds,
            [
                *(spec.column for spec in specs),
                *group_columns,
                *self._correlation_columns(specs),
            ],
        )
        expressions, values = self._aggregate_expressions(specs)
        groups = ", ".join(quote_identifier(name) for name in group_columns)
        select_list = [
            *(quote_identifier(name) for name in group_columns),
            *expressions,
        ]
        if not select_list:
            raise ValueError("At least one aggregate or group column is required")
        group_clause = f" GROUP BY {groups}" if groups else ""
        sql = f"SELECT {', '.join(select_list)} FROM read_parquet(?){group_clause}"
        return self._execute_arrow(sql, [*values, str(ds.path)], ds)

    def sample(
        self,
        ds: DatasetRef,
        fraction: float,
        seed: int,
        stratify_on: str | None = None,
    ) -> pyarrow.Table:
        """Select a deterministic approximate fraction using Parquet row numbers."""
        return self._sample_columns(ds, fraction, seed, None, stratify_on)

    def sample_columns(
        self,
        ds: DatasetRef,
        fraction: float,
        seed: int,
        columns: list[str],
        stratify_on: str | None = None,
    ) -> pyarrow.Table:
        """Select a deterministic row sample and project only requested columns."""
        if not columns:
            raise ValueError("columns must contain at least one column")
        return self._sample_columns(ds, fraction, seed, columns, stratify_on)

    def _sample_columns(
        self,
        ds: DatasetRef,
        fraction: float,
        seed: int,
        columns: list[str] | None,
        stratify_on: str | None,
    ) -> pyarrow.Table:
        if not 0 <= fraction <= 1:
            raise ValueError("fraction must be between 0 and 1 inclusive")
        schema = self.schema(ds)
        selected = columns if columns is not None else [name for name, _ in schema]
        self._validate_columns(ds, [*selected, *([stratify_on] if stratify_on else [])])
        threshold = round(fraction * 1_000_000)
        existing = {name for name, _ in schema}
        index_name = "__glassbox_row_index"
        while index_name in existing:
            index_name = f"_{index_name}"
        index = quote_identifier(index_name)
        # Hash includes a bound seed; a common threshold gives each class the
        # same expected sampling fraction while retaining stable row identity.
        projection = ", ".join(f"source.{quote_identifier(name)}" for name in selected)
        sql = (
            f"WITH {quote_identifier('source')} AS (SELECT *, "
            f"{quote_identifier('file_row_number')} AS {index} "
            "FROM read_parquet(?, file_row_number=true)) "
            f"SELECT {projection} FROM {quote_identifier('source')} AS source "
            f"WHERE hash(source.{index}, ?"
            f"{', source.' + quote_identifier(stratify_on) if stratify_on else ''}) "
            "% 1000000 < ?"
        )
        return self._execute_arrow(sql, [str(ds.path), seed, threshold], ds)

    def to_arrow(
        self,
        ds: DatasetRef,
        columns: list[str] | None = None,
        limit: int | None = None,
    ) -> pyarrow.Table:
        """Read a projected and optionally bounded Arrow table."""
        if limit is not None and limit < 0:
            raise ValueError("limit must be non-negative")
        selected = (
            columns if columns is not None else [name for name, _ in self.schema(ds)]
        )
        self._validate_columns(ds, selected)
        if not selected:
            raise ValueError("columns must contain at least one column")
        projection = ", ".join(quote_identifier(name) for name in selected)
        limit_clause = " LIMIT ?" if limit is not None else ""
        parameters: list[Any] = [str(ds.path)]
        if limit is not None:
            parameters.append(limit)
        sql = f"SELECT {projection} FROM read_parquet(?)" + limit_clause
        return self._execute_arrow(sql, parameters, ds)

    def to_arrow_rows(
        self, ds: DatasetRef, columns: list[str], row_indices: pyarrow.Array
    ) -> pyarrow.Table:
        """Read selected original Parquet rows without materializing other rows.

        This implementation-only helper keeps a compact Arrow index vector and
        joins it inside DuckDB; the small DataEngine protocol stays unchanged.
        """
        self._validate_columns(ds, columns)
        if not columns:
            raise ValueError("columns must contain at least one column")
        index_table = pyarrow.table({"row_index": row_indices.cast(pyarrow.int64())})
        relation_name = "__glassbox_selected_rows"
        self._connection.register(relation_name, index_table)
        projection = ", ".join(f"source.{quote_identifier(name)}" for name in columns)
        sql = (
            "WITH source AS (SELECT *, "
            f"{quote_identifier('file_row_number')} AS {quote_identifier('row_index')} "
            "FROM read_parquet(?, file_row_number=true)) "
            f"SELECT {projection} FROM source JOIN {quote_identifier(relation_name)} "
            f"USING ({quote_identifier('row_index')}) "
            f"ORDER BY source.{quote_identifier('row_index')}"
        )
        try:
            return self._execute_arrow(sql, [str(ds.path)], ds)
        finally:
            self._connection.unregister(relation_name)

    def duplicate_row_count(
        self,
        ds: DatasetRef,
        columns: list[str] | None = None,
        *,
        exact: bool = False,
    ) -> DuplicateCount:
        """Count duplicates exactly for narrow data, hashed for wide data.

        Wide tables use two salted 64-bit row hashes to avoid hashing and
        grouping a 150-column payload. The result is exact unless both
        independent hashes collide for a distinct row. At 2.3 million rows,
        the birthday bound for a 128-bit combined key is below 8e-27.
        Pass ``exact=True`` to force STRUCT_PACK grouping at any width.
        """
        selected = columns if columns is not None else [n for n, _ in self.schema(ds)]
        if not selected:
            raise ValueError("columns must contain at least one column")
        self._validate_columns(ds, selected)
        fields = ", ".join(
            f"c{index} := {quote_identifier(name)}"
            for index, name in enumerate(selected)
        )
        if len(selected) <= 50 or exact:
            sql = (
                "SELECT COUNT(*), COUNT(DISTINCT STRUCT_PACK("
                + fields
                + ")) FROM read_parquet(?)"
            )
        else:
            first = f"hash(STRUCT_PACK({fields}, salt := 0))"
            second = f"hash(STRUCT_PACK({fields}, salt := 1))"
            sql = (
                "WITH row_keys AS (SELECT "
                + first
                + " AS h1, "
                + second
                + " AS h2 FROM read_parquet(?)) SELECT COUNT(*), "
                "COUNT(DISTINCT STRUCT_PACK(h1 := h1, h2 := h2)) FROM row_keys"
            )
        row = self._execute(sql, [str(ds.path)], ds).fetchone()
        total = int(row[0])
        distinct = int(row[1])
        return DuplicateCount(
            total_rows=total,
            distinct_rows=distinct,
            duplicate_rows=total - distinct,
        )

    def top_values(self, ds: DatasetRef, column: str, k: int) -> pyarrow.Table:
        """Return exact value counts for the top ``k`` values.

        This operation can be expensive for columns with millions of distinct
        values; callers should guard it with a cardinality screen.
        """
        if k < 1:
            raise ValueError("k must be at least 1")
        self._validate_columns(ds, [column])
        quoted = quote_identifier(column)
        sql = (
            f"SELECT {quoted} AS value, COUNT(*) AS count "
            f"FROM read_parquet(?) WHERE {quoted} IS NOT NULL "
            f"GROUP BY {quoted} ORDER BY count DESC, value LIMIT ?"
        )
        return self._execute_arrow(sql, [str(ds.path), k], ds)

    def top_value_share(self, ds: DatasetRef, column: str) -> float:
        """Return the exact largest non-null value share for a column."""
        counts = self.top_values(ds, column, 1)
        if counts.num_rows == 0:
            return 0.0
        top_count = int(counts.column("count")[0].as_py())
        non_null = (
            self.aggregate(ds, [AggSpec(func="count", column=column, alias="non_null")])
            .column("non_null")[0]
            .as_py()
        )
        return top_count / int(non_null) if non_null else 0.0

    def histogram(
        self, ds: DatasetRef, column: str, bins: int, lo: float, hi: float
    ) -> pyarrow.Table:
        """Return exact fixed-width bins and explicit under/overflow buckets."""
        if bins < 1 or hi <= lo:
            raise ValueError("bins must be positive and hi must exceed lo")
        self._validate_columns(ds, [column])
        quoted = quote_identifier(column)
        sql = (
            "WITH source AS (SELECT " + quoted + " AS value FROM read_parquet(?)), "
            "bucketed AS (SELECT CASE WHEN value < ? THEN -1 "
            "WHEN value > ? THEN ? ELSE LEAST(?, GREATEST(0, "
            "CAST(FLOOR((value - ?) / (? - ?) * ?) AS INTEGER))) END AS bin_index "
            "FROM source WHERE value IS NOT NULL), counts AS ("
            "SELECT bin_index, COUNT(*) AS count FROM bucketed GROUP BY bin_index), "
            "indices AS (SELECT UNNEST(GENERATE_SERIES(0, ? - 1)) AS bin_index) "
            "SELECT indices.bin_index, COALESCE(counts.count, 0) AS count, "
            "(SELECT COUNT(*) FROM bucketed WHERE bin_index = -1) AS underflow, "
            f"(SELECT COUNT(*) FROM bucketed WHERE bin_index = {bins}) AS overflow "
            "FROM indices LEFT JOIN counts USING (bin_index) ORDER BY indices.bin_index"
        )
        params: list[Any] = [
            str(ds.path),
            lo,
            hi,
            bins,
            bins - 1,
            lo,
            hi,
            lo,
            bins,
            bins,
        ]
        return self._execute_arrow(sql, params, ds)

    def outlier_counts(
        self, ds: DatasetRef, column: str, bounds: list[tuple[float, float]]
    ) -> pyarrow.Table:
        """Count values outside each supplied pair in a single Parquet scan."""
        self._validate_columns(ds, [column])
        if not bounds:
            return pyarrow.table({"bound_index": [], "below": [], "above": []})
        quoted = quote_identifier(column)
        expressions: list[str] = []
        params: list[Any] = [str(ds.path)]
        for index, (lower, upper) in enumerate(bounds):
            expressions.extend(
                [
                    f"COUNT(*) FILTER (WHERE {quoted} < ?) AS below_{index}",
                    f"COUNT(*) FILTER (WHERE {quoted} > ?) AS above_{index}",
                ]
            )
            params.extend([lower, upper])
        sql = f"SELECT {', '.join(expressions)} FROM read_parquet(?)"
        # Keep binding order aligned with SQL's FROM relation first by selecting
        # from a CTE whose path parameter precedes the aggregate parameters.
        sql = (
            f"WITH source AS (SELECT {quoted} FROM read_parquet(?)) "
            f"SELECT {', '.join(expressions)} FROM source"
        )
        row = self._execute_arrow(sql, [str(ds.path), *params[1:]], ds).to_pylist()[0]
        return pyarrow.table(
            {
                "bound_index": list(range(len(bounds))),
                "below": [int(row[f"below_{i}"]) for i in range(len(bounds))],
                "above": [int(row[f"above_{i}"]) for i in range(len(bounds))],
            }
        )

    def mad(self, ds: DatasetRef, column: str, median: float) -> float | None:
        """Compute exact median absolute deviation; DuckDB may spill for large data."""
        self._validate_columns(ds, [column])
        quoted = quote_identifier(column)
        result = self._execute(
            f"SELECT QUANTILE_CONT(ABS({quoted} - ?), 0.5) FROM read_parquet(?)",
            [median, str(ds.path)],
            ds,
        ).fetchone()[0]
        return None if result is None else float(result)

    def category_stats(
        self, ds: DatasetRef, column: str, top_k: int, rare_threshold: int
    ) -> pyarrow.Table:
        """Exact grouped statistics with only top-k categories transferred."""
        if top_k < 1 or rare_threshold < 1:
            raise ValueError("top_k and rare_threshold must be positive")
        self._validate_columns(ds, [column])
        quoted = quote_identifier(column)
        sql = (
            f"WITH levels AS (SELECT {quoted} AS value, COUNT(*) AS n "
            f"FROM read_parquet(?) WHERE {quoted} IS NOT NULL GROUP BY {quoted}), "
            "totals AS (SELECT SUM(n) AS total FROM levels), "
            "summary AS (SELECT COUNT(*) AS distinct_levels, SUM(n) AS non_null_rows, "
            "COUNT(*) FILTER (WHERE n < ?) AS rare_levels, "
            "SUM(n) FILTER (WHERE n < ?) AS rare_rows, "
            "SUM(-((n / NULLIF(totals.total, 0)) * "
            "LN(n / NULLIF(totals.total, 0)))) AS entropy "
            "FROM levels CROSS JOIN totals) SELECT summary.*, "
            "(SELECT COALESCE(SUM(n), 0) FROM (SELECT n FROM levels "
            "ORDER BY n DESC, value LIMIT ?)) AS top_k_rows, "
            "(SELECT LIST(STRUCT_PACK(value := value, count := n) "
            "ORDER BY n DESC, value) "
            "FROM (SELECT value, n FROM levels "
            "ORDER BY n DESC, value LIMIT ?)) AS top_values "
            "FROM summary"
        )
        return self._execute_arrow(
            sql, [str(ds.path), rare_threshold, rare_threshold, top_k, top_k], ds
        )

    def category_stats_sample(
        self,
        ds: DatasetRef,
        column: str,
        top_k: int,
        rare_threshold: int,
        fraction: float,
        seed: int,
        stratify_on: str | None = None,
    ) -> pyarrow.Table:
        """Estimate category statistics on the deterministic engine sample."""
        self._validate_columns(ds, [column])
        sampled = self.sample(ds, fraction, seed, stratify_on)
        relation = "__glassbox_category_sample"
        self._connection.register(relation, sampled)
        quoted = quote_identifier(column)
        try:
            sql = (
                f"WITH levels AS (SELECT {quoted} AS value, COUNT(*) AS n FROM "
                f"{quote_identifier(relation)} WHERE {quoted} IS NOT NULL "
                f"GROUP BY {quoted}), "
                "totals AS (SELECT SUM(n) AS total FROM levels), "
                "summary AS (SELECT COUNT(*) AS distinct_levels, "
                "SUM(n) AS non_null_rows, "
                "COUNT(*) FILTER (WHERE n < ?) AS rare_levels, "
                "SUM(n) FILTER (WHERE n < ?) AS rare_rows, "
                "SUM(-((n / NULLIF(totals.total, 0)) * "
                "LN(n / NULLIF(totals.total, 0)))) AS entropy "
                "FROM levels CROSS JOIN totals) SELECT summary.*, "
                "(SELECT COALESCE(SUM(n), 0) FROM (SELECT n FROM levels "
                "ORDER BY n DESC, value LIMIT ?)) AS top_k_rows, "
                "(SELECT LIST(STRUCT_PACK(value := value, count := n) "
                "ORDER BY n DESC, value) FROM (SELECT value, n FROM levels "
                "ORDER BY n DESC, value LIMIT ?)) AS top_values FROM summary"
            )
            try:
                return self._connection.execute(
                    sql, [rare_threshold, rare_threshold, top_k, top_k]
                ).to_arrow_table()
            except duckdb.Error as exc:
                raise DuckDBFailureError("DuckDB category sample query failed") from exc
        finally:
            self._connection.unregister(relation)

    def _execute(self, sql: str, parameters: list[Any], ds: DatasetRef) -> Any:
        self._require_file(ds)
        try:
            return self._connection.execute(sql, parameters)
        except duckdb.OutOfMemoryException as exc:
            raise MemoryLimitError(
                f"DuckDB exceeded its configured memory limit: {exc}"
            ) from exc
        except duckdb.Error as exc:
            message = str(exc)
            if (
                "referenced column" in message.lower()
                or "column not found" in message.lower()
            ):
                raise InvalidColumnError("Invalid column in DuckDB query") from exc
            raise DuckDBFailureError("DuckDB query failed") from exc

    def _execute_arrow(
        self, sql: str, parameters: list[Any], ds: DatasetRef
    ) -> pyarrow.Table:
        try:
            return self._execute(sql, parameters, ds).to_arrow_table()
        except GlassboxError:
            raise
        except duckdb.OutOfMemoryException as exc:
            raise MemoryLimitError(
                f"DuckDB exceeded its configured memory limit: {exc}"
            ) from exc
        except duckdb.Error as exc:
            raise DuckDBFailureError("DuckDB query failed") from exc

    @staticmethod
    def _require_file(ds: DatasetRef) -> None:
        if not ds.path.is_file():
            raise MissingFileError("Parquet dataset file does not exist")

    def _validate_columns(self, ds: DatasetRef, names: list[str]) -> None:
        available = {name for name, _ in self.schema(ds)}
        missing = [name for name in names if name not in available]
        if missing:
            raise InvalidColumnError(f"Unknown column: {missing[0]}")

    @staticmethod
    def _correlation_columns(specs: list[AggSpec]) -> list[str]:
        columns: list[str] = []
        for spec in specs:
            if spec.func == "corr":
                second_column = (spec.params or {}).get("other_column")
                if not isinstance(second_column, str):
                    raise ValueError("corr requires params['other_column']")
                columns.append(second_column)
        return columns

    @staticmethod
    def _aggregate_expressions(
        specs: list[AggSpec],
    ) -> tuple[list[str], list[Any]]:
        expressions: list[str] = []
        parameters: list[Any] = []
        for spec in specs:
            column = quote_identifier(spec.column)
            alias = quote_identifier(spec.alias)
            if spec.func == "count":
                expression = f"COUNT({column})"
            elif spec.func == "count_nulls":
                expression = f"COUNT(*) FILTER (WHERE {column} IS NULL)"
            elif spec.func == "count_distinct":
                expression = f"COUNT(DISTINCT {column})"
            elif spec.func == "approx_count_distinct":
                expression = f"APPROX_COUNT_DISTINCT({column})"
            elif spec.func in {"min", "max"}:
                expression = f"{spec.func.upper()}({column})"
            elif spec.func == "mean":
                expression = f"AVG({column})"
            elif spec.func == "stddev":
                expression = f"STDDEV_SAMP({column})"
            elif spec.func in {"quantile", "approx_quantile"}:
                quantile = (spec.params or {}).get("q", 0.5)
                if not isinstance(quantile, (int, float)) or not 0 <= quantile <= 1:
                    raise ValueError("quantile requires params['q'] between 0 and 1")
                if spec.func == "quantile":
                    expression = f"QUANTILE_CONT({column}, ?)"
                else:
                    expression = f"APPROX_QUANTILE({column}, CAST(? AS FLOAT))"
                parameters.append(quantile)
            elif spec.func == "corr":
                other_column = (spec.params or {})["other_column"]
                if not isinstance(other_column, str):
                    raise ValueError("corr requires params['other_column']")
                expression = f"CORR({column}, {quote_identifier(other_column)})"
            elif spec.func == "skewness":
                expression = f"SKEWNESS({column})"
            elif spec.func == "kurtosis":
                expression = f"KURTOSIS({column})"
            elif spec.func == "count_zeros":
                expression = f"COUNT(*) FILTER (WHERE {column} = 0)"
            elif spec.func == "count_negatives":
                expression = f"COUNT(*) FILTER (WHERE {column} < 0)"
            elif spec.func in {"min_length", "max_length", "avg_length"}:
                function = {
                    "min_length": "MIN",
                    "max_length": "MAX",
                    "avg_length": "AVG",
                }[spec.func]
                expression = f"{function}(LENGTH({column}))"
            else:
                raise ValueError(f"Unsupported aggregate function: {spec.func}")
            expressions.append(f"{expression} AS {alias}")
        return expressions, parameters
