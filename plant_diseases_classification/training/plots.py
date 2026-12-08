"""Matplotlib plots written to ``plots/`` and logged to MLflow."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Dict, List, Sequence

import matplotlib
import numpy as np

from plant_diseases_classification.paths import ensure_directory

STYLE = {
    "figure.figsize": (9.0, 5.4),
    "figure.dpi": 150,
    "axes.grid": True,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.titlesize": 11,
    "axes.labelsize": 10,
    "legend.fontsize": 9,
}


def _pyplot():
    """Return pyplot configured for headless rendering."""
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update(STYLE)
    return plt


def _values(history: Dict[str, List[float]], key: str) -> List[float]:
    return list(history.get(key) or [])


def _plot_series(axis, values: List[float], label: str, **kwargs: Any) -> None:
    if values:
        axis.plot(range(1, len(values) + 1), values, label=label, **kwargs)


def save_training_history(history: Dict[str, List[float]], output_dir: Path) -> List[Path]:
    """Write loss, validation and learning-rate plots plus a history CSV."""
    plt = _pyplot()
    directory = ensure_directory(Path(output_dir))
    written: List[Path] = []
    max_epochs = max((len(values) for values in history.values()), default=0)

    if max_epochs:
        figure, axes = plt.subplots(1, 2, figsize=(12.0, 4.8))
        _plot_series(axes[0], _values(history, "train_loss"), "train loss", marker="o")
        _plot_series(axes[0], _values(history, "val_loss"), "val loss", marker="o")
        axes[0].set_title("Loss")
        axes[0].set_xlabel("epoch")
        axes[0].legend()
        _plot_series(axes[1], _values(history, "val_macro_f1"), "val macro F1", marker="o")
        _plot_series(axes[1], _values(history, "val_accuracy"), "val accuracy", marker="o")
        axes[1].set_title("Validation quality")
        axes[1].set_xlabel("epoch")
        axes[1].set_ylim(0.0, 1.0)
        axes[1].legend()
        figure.tight_layout()
        path = directory / "training_loss_and_metrics.png"
        figure.savefig(path)
        plt.close(figure)
        written.append(path)

        figure, axis = plt.subplots()
        _plot_series(axis, _values(history, "train_loss"), "train loss", marker="o")
        _plot_series(axis, _values(history, "val_loss"), "val loss", marker="o")
        axis.set_title("Loss by epoch")
        axis.set_xlabel("epoch")
        axis.set_ylabel("cross entropy")
        axis.legend()
        figure.tight_layout()
        path = directory / "loss_curves.png"
        figure.savefig(path)
        plt.close(figure)
        written.append(path)

        figure, axis = plt.subplots()
        _plot_series(axis, _values(history, "val_macro_f1"), "macro F1", marker="o")
        _plot_series(axis, _values(history, "val_accuracy"), "accuracy", marker="o")
        _plot_series(axis, _values(history, "val_top3"), "top-3", marker="o")
        axis.set_title("Validation metrics")
        axis.set_xlabel("epoch")
        axis.set_ylim(0.0, 1.0)
        axis.legend()
        figure.tight_layout()
        path = directory / "validation_metrics.png"
        figure.savefig(path)
        plt.close(figure)
        written.append(path)

    learning_rate = _values(history, "learning_rate")
    if learning_rate:
        figure, axis = plt.subplots()
        _plot_series(axis, learning_rate, "learning rate", marker="o", color="tab:purple")
        axis.set_title("Learning rate schedule")
        axis.set_xlabel("epoch")
        axis.set_ylabel("learning rate")
        axis.ticklabel_format(axis="y", style="sci", scilimits=(0, 0))
        figure.tight_layout()
        path = directory / "learning_rate.png"
        figure.savefig(path)
        plt.close(figure)
        written.append(path)

    if max_epochs:
        history_path = directory / "training_history.csv"
        keys = [
            "train_loss",
            "val_loss",
            "val_macro_f1",
            "val_accuracy",
            "val_top3",
            "val_crop_accuracy",
            "learning_rate",
        ]
        with history_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["epoch", *keys])
            for index in range(max_epochs):
                row = [index + 1]
                for key in keys:
                    values = history.get(key) or []
                    row.append(values[index] if index < len(values) else "")
                writer.writerow(row)
        written.append(history_path)

    return written


def save_test_plots(metrics: Dict[str, Any], labels: Sequence[str], output_dir: Path) -> List[Path]:
    """Write the confusion matrix, reliability diagram and worst-class F1 plot."""
    plt = _pyplot()
    directory = ensure_directory(Path(output_dir))
    written: List[Path] = []
    matrix = np.asarray(metrics["confusion_matrix"], dtype=np.float64)
    size = max(int(matrix.shape[0]), 1)
    figure_size = 9.0 if size <= 40 else 12.0
    figure, axis = plt.subplots(figsize=(figure_size, figure_size))
    image = axis.imshow(matrix, cmap="Blues", interpolation="nearest")
    figure.colorbar(image, ax=axis, fraction=0.046, pad=0.04)
    axis.set_title("Confusion matrix (test)")
    axis.set_xlabel("predicted class")
    axis.set_ylabel("true class")
    if size <= 30:
        axis.set_xticks(range(size))
        axis.set_yticks(range(size))
        axis.set_xticklabels(list(labels), rotation=90, fontsize=6)
        axis.set_yticklabels(list(labels), fontsize=6)
    else:
        axis.set_xticks([])
        axis.set_yticks([])
    figure.tight_layout()
    path = directory / "confusion_matrix.png"
    figure.savefig(path)
    plt.close(figure)
    written.append(path)

    reliability = metrics.get("reliability_bins") or []
    plot_bins = [item for item in reliability if item.get("count")]
    if plot_bins:
        figure, axis = plt.subplots()
        confidences = [float(item["confidence"]) for item in plot_bins]
        accuracies = [float(item["accuracy"]) for item in plot_bins]
        axis.plot([0.0, 1.0], [0.0, 1.0], linestyle="--", color="grey", label="perfect")
        axis.plot(confidences, accuracies, marker="o", label="model")
        axis.set_title(f"Reliability diagram (ECE={metrics['ece']:.4f})")
        axis.set_xlabel("mean confidence")
        axis.set_ylabel("observed accuracy")
        axis.set_xlim(0.0, 1.0)
        axis.set_ylim(0.0, 1.0)
        axis.legend()
        figure.tight_layout()
        path = directory / "reliability_diagram.png"
        figure.savefig(path)
        plt.close(figure)
        written.append(path)

    per_class = metrics.get("per_class") or []
    if per_class:
        ranked = sorted(per_class, key=lambda item: float(item["f1"]))
        selected = ranked[:20]
        figure, axis = plt.subplots(figsize=(10.0, 6.4))
        names = [item["label"] for item in selected]
        values = [float(item["f1"]) for item in selected]
        positions = np.arange(len(selected))
        axis.barh(positions, values, color="tab:green")
        axis.set_yticks(positions)
        axis.set_yticklabels(names, fontsize=7)
        axis.invert_yaxis()
        axis.set_xlim(0.0, 1.0)
        axis.set_title("Lowest per-class F1 (test)")
        axis.set_xlabel("F1")
        figure.tight_layout()
        path = directory / "per_class_f1.png"
        figure.savefig(path)
        plt.close(figure)
        written.append(path)

    return written


def save_top_confusions(metrics: Dict[str, Any], output_dir: Path, limit: int = 25) -> Path | None:
    """Plot the most frequent confusions, or return ``None`` when there are none."""
    rows = metrics.get("top_confusions") or []
    if not rows:
        return None
    plt = _pyplot()
    selected = list(reversed(rows[: int(limit)]))
    figure, axis = plt.subplots(figsize=(10.0, 6.8))
    labels = [f"{row['true_label']}\n-> {row['predicted_label']}" for row in selected]
    values = [int(row["count"]) for row in selected]
    positions = np.arange(len(selected))
    axis.barh(positions, values, color="tab:red")
    axis.set_yticks(positions)
    axis.set_yticklabels(labels, fontsize=6)
    axis.set_title("Most frequent confusions (test)")
    axis.set_xlabel("images")
    figure.tight_layout()
    path = ensure_directory(Path(output_dir)) / "top_confusions.png"
    figure.savefig(path)
    plt.close(figure)
    return path
