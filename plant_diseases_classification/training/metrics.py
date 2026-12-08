"""Metric implementations used by training, evaluation and model cards."""

from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

import numpy as np


def top_k_accuracy(probabilities: np.ndarray, targets: np.ndarray, k: int = 3) -> float:
    """Fraction of samples whose true class is within the top ``k`` scores."""
    if targets.size == 0:
        return 0.0
    k = max(1, min(int(k), probabilities.shape[1]))
    top_k = np.argsort(-probabilities, axis=1)[:, :k]
    hits = [target in row for target, row in zip(targets.tolist(), top_k.tolist())]
    return float(np.mean(hits))


def macro_f1_score(
    targets: np.ndarray,
    predictions: np.ndarray,
    num_classes: int,
) -> Tuple[float, np.ndarray]:
    """Macro F1 without a scikit-learn dependency."""
    f1_values = np.zeros(int(num_classes), dtype=np.float64)
    for class_index in range(int(num_classes)):
        true_positive = int(np.sum((predictions == class_index) & (targets == class_index)))
        false_positive = int(np.sum((predictions == class_index) & (targets != class_index)))
        false_negative = int(np.sum((predictions != class_index) & (targets == class_index)))
        denominator = 2 * true_positive + false_positive + false_negative
        f1_values[class_index] = 2.0 * true_positive / denominator if denominator > 0 else 0.0
    return float(np.mean(f1_values)), f1_values


def expected_calibration_error(
    confidences: np.ndarray,
    correct: np.ndarray,
    n_bins: int = 15,
) -> Tuple[float, List[Dict[str, Any]]]:
    """Expected calibration error, also returning the per-bin reliability data."""
    boundaries = np.linspace(0.0, 1.0, int(n_bins) + 1)
    total = max(int(confidences.size), 1)
    ece = 0.0
    bins: List[Dict[str, Any]] = []
    for index in range(int(n_bins)):
        lower = float(boundaries[index])
        upper = float(boundaries[index + 1])
        if index == int(n_bins) - 1:
            mask = (confidences >= lower) & (confidences <= upper)
        else:
            mask = (confidences >= lower) & (confidences < upper)
        count = int(mask.sum())
        if count == 0:
            bins.append(
                {
                    "lower": lower,
                    "upper": upper,
                    "count": 0,
                    "accuracy": None,
                    "confidence": None,
                }
            )
            continue
        accuracy = float(correct[mask].mean())
        confidence = float(confidences[mask].mean())
        ece += abs(accuracy - confidence) * (count / total)
        bins.append(
            {
                "lower": lower,
                "upper": upper,
                "count": count,
                "accuracy": accuracy,
                "confidence": confidence,
            }
        )
    return float(ece), bins


def confusion_matrix(
    targets: np.ndarray,
    predictions: np.ndarray,
    num_classes: int,
) -> np.ndarray:
    """Build a ``num_classes x num_classes`` target/prediction count matrix."""
    matrix = np.zeros((int(num_classes), int(num_classes)), dtype=np.int64)
    for target, prediction in zip(targets.tolist(), predictions.tolist()):
        matrix[int(target), int(prediction)] += 1
    return matrix


def compute_classification_metrics(
    targets: np.ndarray,
    predictions: np.ndarray,
    probabilities: np.ndarray,
    *,
    crop_targets: np.ndarray,
    crop_predictions: np.ndarray,
    labels: Sequence[str],
    crop_ids: Sequence[str],
    class_crop_ids: Sequence[str],
) -> Dict[str, Any]:
    """Compute the full test metric bundle from condition and crop predictions.

    Returns accuracy, macro-F1, top-3, crop accuracy, ECE, per-class F1,
    reliability bins and the confusion matrix.
    """
    accuracy = float(np.mean(predictions == targets)) if targets.size else 0.0
    macro_f1, per_class_f1 = macro_f1_score(targets, predictions, len(labels))
    top_3 = top_k_accuracy(probabilities, targets, k=3)
    confidences = probabilities[np.arange(len(predictions)), predictions]
    correct = (predictions == targets).astype(np.float64)
    ece, reliability = expected_calibration_error(confidences, correct)
    crop_accuracy = float(np.mean(crop_targets == crop_predictions)) if crop_targets.size else 0.0

    per_class = []
    for index, label in enumerate(labels):
        per_class.append(
            {
                "label": label,
                "crop_id": class_crop_ids[index],
                "f1": float(per_class_f1[index]),
                "support": int(np.sum(targets == index)),
            }
        )

    return {
        "accuracy": accuracy,
        "macro_f1": macro_f1,
        "top3_accuracy": top_3,
        "crop_accuracy": crop_accuracy,
        "ece": ece,
        "num_samples": int(targets.size),
        "num_classes": int(len(labels)),
        "num_crops": int(len(crop_ids)),
        "per_class": per_class,
        "reliability_bins": reliability,
        "confusion_matrix": confusion_matrix(targets, predictions, len(labels)),
    }


def top_confusions(
    matrix: np.ndarray,
    labels: Sequence[str],
    limit: int = 30,
) -> List[Dict[str, Any]]:
    """Return the most frequent off-diagonal confusions, sorted by count."""
    rows: List[Dict[str, Any]] = []
    for true_index, true_label in enumerate(labels):
        for predicted_index, predicted_label in enumerate(labels):
            if true_index == predicted_index:
                continue
            count = int(matrix[true_index, predicted_index])
            if count > 0:
                rows.append(
                    {
                        "true_label": true_label,
                        "predicted_label": predicted_label,
                        "count": count,
                    }
                )
    rows.sort(key=lambda row: row["count"], reverse=True)
    return rows[: int(limit)]
