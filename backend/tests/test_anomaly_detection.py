"""Tests for statistical & Isolation Forest anomaly detection and synthetic evaluation."""

from backend.app.anomaly_detection.anomaly_service import classify_severity
from backend.app.anomaly_detection.evaluation import (
    evaluate_detectors_on_synthetic,
    generate_synthetic_business_series,
)
from backend.app.anomaly_detection.isolation_forest import detect_isolation_forest_anomalies
from backend.app.anomaly_detection.statistical import (
    StatisticalAnomalyConfig,
    detect_statistical_anomalies,
)


def test_synthetic_anomaly_detection_evaluation():
    metrics = evaluate_detectors_on_synthetic()
    assert metrics["injected_anomaly_count"] == 5

    # Both detectors should achieve strong recall & precision on sharp synthetic anomalies
    stat = metrics["statistical_zscore"]
    iso = metrics["isolation_forest"]
    ens = metrics["combined_ensemble"]

    assert stat["recall"] >= 0.8
    assert stat["f1_score"] >= 0.7
    assert iso["recall"] >= 0.8
    assert ens["recall"] >= 0.8
    assert ens["false_positive_rate"] <= 0.1


def test_detector_outputs_structured_records():
    df, _injected = generate_synthetic_business_series(n_days=60, anomaly_indices=[25, 45])
    stat_hits = detect_statistical_anomalies(
        df,
        timestamp_col="order_date",
        value_col="total_revenue",
        metric_name="daily_revenue",
        config=StatisticalAnomalyConfig(zscore_threshold=2.5, rolling_window=14, min_periods=7),
    )
    if_hits = detect_isolation_forest_anomalies(
        df,
        timestamp_col="order_date",
        feature_cols=["total_revenue", "order_count", "avg_order_value", "units_sold", "freight_share_pct"],
        primary_metric_col="total_revenue",
        contamination=0.05,
    )
    assert len(stat_hits) >= 2
    assert len(if_hits) >= 2
    for hit in stat_hits + if_hits:
        assert "observed_value" in hit
        assert "expected_value" in hit
        assert "deviation_pct" in hit
        assert "explanation" in hit


def test_severity_classification_thresholds():
    assert classify_severity(deviation_pct=-65.0, z_score=-4.2, isolation_score=-0.2) == "critical"
    assert classify_severity(deviation_pct=-42.0, z_score=-3.3, isolation_score=None) == "high"
    assert classify_severity(deviation_pct=-26.0, z_score=-2.6, isolation_score=None) == "medium"
    assert classify_severity(deviation_pct=-10.0, z_score=-1.5, isolation_score=-0.02) == "low"
