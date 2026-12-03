"""Tests for metric helpers and plotting input shaping."""

from __future__ import annotations

import numpy as np

from plant_diseases_classification.training.metrics import (
    compute_classification_metrics,
    expected_calibration_error,
    macro_f1_score,
    top_confusions,
    top_k_accuracy,
)


def test_top_k_accuracy_counts_hits() -> None:
    probabilities = np.array(
        [
            [0.7, 0.2, 0.1],
            [0.2, 0.6, 0.2],
            [0.1, 0.2, 0.7],
        ]
    )
    targets = np.array([0, 1, 0])
    assert top_k_accuracy(probabilities, targets, k=1) == 2.0 / 3.0
    assert top_k_accuracy(probabilities, targets, k=2) == 2.0 / 3.0


def test_macro_f1_ignores_absent_classes() -> None:
    targets = np.array([0, 0, 1, 1])
    predictions = np.array([0, 1, 1, 1])
    score, per_class = macro_f1_score(targets, predictions, num_classes=3)
    assert per_class.shape == (3,)
    assert per_class[2] == 0.0
    assert score == np.mean([2.0 / 3.0, 0.8, 0.0])


def test_expected_calibration_error_is_zero_when_confidences_match() -> None:
    confidences = np.array([0.0, 1.0])
    correct = np.array([0.0, 1.0])
    error, bins = expected_calibration_error(confidences, correct, n_bins=2)
    assert error == 0.0
    assert len(bins) == 2


def test_compute_classification_metrics_contract() -> None:
    probabilities = np.array(
        [
            [0.9, 0.05, 0.05],
            [0.1, 0.8, 0.1],
            [0.2, 0.2, 0.6],
        ]
    )
    targets = np.array([0, 1, 2])
    metrics = compute_classification_metrics(
        targets,
        probabilities.argmax(axis=1),
        probabilities,
        crop_targets=np.array([0, 0, 1]),
        crop_predictions=np.array([0, 0, 1]),
        labels=["apple___healthy", "apple___scab", "tomato___healthy"],
        crop_ids=["apple", "tomato"],
        class_crop_ids=["apple", "apple", "tomato"],
    )
    assert metrics["accuracy"] == 1.0
    assert metrics["macro_f1"] == 1.0
    assert metrics["crop_accuracy"] == 1.0
    assert metrics["num_samples"] == 3
    assert metrics["confusion_matrix"].shape == (3, 3)


def test_top_confusions_sorts_by_count() -> None:
    matrix = np.array([[0, 5, 1], [2, 0, 0], [0, 0, 0]])
    rows = top_confusions(matrix, ["a", "b", "c"], limit=2)
    assert rows[0]["count"] == 5
    assert rows[0]["true_label"] == "a"
    assert rows[0]["predicted_label"] == "b"
