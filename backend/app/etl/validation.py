"""Data validation and quarantine tracking for ETL pipelines."""

from dataclasses import dataclass, field

import pandas as pd


@dataclass
class DatasetValidationStats:
    """Record counts for a single dataset during validation."""

    input_rows: int
    valid_rows: int
    rejected_rows: int
    reasons: dict[str, int] = field(default_factory=dict)


@dataclass
class ValidationReport:
    """Aggregated validation statistics across all ETL tables."""

    tables: dict[str, DatasetValidationStats] = field(default_factory=dict)

    @property
    def total_input_rows(self) -> int:
        return sum(s.input_rows for s in self.tables.values())

    @property
    def total_valid_rows(self) -> int:
        return sum(s.valid_rows for s in self.tables.values())

    @property
    def total_rejected_rows(self) -> int:
        return sum(s.rejected_rows for s in self.tables.values())

    def to_dict(self) -> dict[str, dict]:
        return {
            name: {
                "input_rows": s.input_rows,
                "valid_rows": s.valid_rows,
                "rejected_rows": s.rejected_rows,
                "reasons": s.reasons,
            }
            for name, s in self.tables.items()
        }


def filter_and_record(
    df: pd.DataFrame,
    valid_mask: pd.Series,
    reason_label: str,
    reasons: dict[str, int],
) -> pd.DataFrame:
    """Filter DataFrame by `valid_mask` and record count of rejected rows under `reason_label`."""
    rejected = int((~valid_mask).sum())
    if rejected > 0:
        reasons[reason_label] = reasons.get(reason_label, 0) + rejected
    return df.loc[valid_mask].copy()


def validate_primary_key(
    df: pd.DataFrame,
    pk_cols: list[str],
    reasons: dict[str, int],
) -> pd.DataFrame:
    """Drop rows with null PKs or duplicate PKs, recording rejection counts."""
    non_null_mask = df[pk_cols].notna().all(axis=1)
    df_non_null = filter_and_record(df, non_null_mask, "null_primary_key", reasons)

    dup_mask = ~df_non_null.duplicated(subset=pk_cols, keep="first")
    return filter_and_record(df_non_null, dup_mask, "duplicate_primary_key", reasons)


def validate_foreign_key(
    df: pd.DataFrame,
    fk_col: str,
    parent_keys: set,
    reasons: dict[str, int],
    label: str | None = None,
) -> pd.DataFrame:
    """Ensure foreign key values exist in `parent_keys`."""
    mask = df[fk_col].isin(parent_keys)
    return filter_and_record(df, mask, label or f"missing_fk_{fk_col}", reasons)
