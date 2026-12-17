import sys
from pathlib import Path

import joblib
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    mean_absolute_error,
    r2_score,
)
from sklearn.model_selection import train_test_split

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.train_ai_model import generate_dataset


def main() -> None:
    # Tạo lại đúng tập dữ liệu 8.000 mẫu và chia 80/20 giống lúc train (seed=42)
    X, y_risk, y_ssl = generate_dataset(n_samples=8000, seed=42)
    _, X_test, _, yr_test, _, ys_test = train_test_split(
        X, y_risk, y_ssl, test_size=0.2, random_state=42
    )

    model_dir = Path(__file__).resolve().parents[1] / "data" / "models"
    clf_path = model_dir / "mold_classifier.pkl"
    reg_path = model_dir / "ssl_regressor.pkl"

    if not clf_path.is_file() or not reg_path.is_file():
        raise FileNotFoundError(
            f"Chưa thấy file .pkl trong {model_dir}. Hãy chạy: python -m scripts.train_ai_model"
        )

    clf = joblib.load(clf_path)
    reg = joblib.load(reg_path)

    yr_pred = clf.predict(X_test)
    ys_pred = reg.predict(X_test)

    total = len(yr_test)
    correct = int((yr_pred == yr_test).sum())
    acc = accuracy_score(yr_test, yr_pred)
    mae = mean_absolute_error(ys_test, ys_pred)
    r2 = r2_score(ys_test, ys_pred)

    print("=== ĐÁNH GIÁ MÔ HÌNH TRÊN TẬP KIỂM THỬ (1.600 MẪU) ===")
    print(f"Accuracy : {acc:.2%} ({correct}/{total} mẫu đúng)")
    print(f"SSL MAE  : {mae:.2f} ngày")
    print(f"SSL R^2  : {r2:.4f}\n")

    print("--- Chi tiết từng lớp (Precision / Recall / F1-score) ---")
    print(
        classification_report(
            yr_test,
            yr_pred,
            target_names=["SAFE (0)", "WARNING (1)", "DANGER (2)"],
            digits=4,
        )
    )

    cm = confusion_matrix(yr_test, yr_pred, labels=[0, 1, 2])
    print("--- Ma trận nhầm lẫn (Hàng: Thực tế | Cột: Dự đoán) ---")
    print(f"{'':<12} {'SAFE(0)':>10} {'WARNING(1)':>12} {'DANGER(2)':>11}")
    labels = ["SAFE (0)", "WARNING (1)", "DANGER (2)"]
    for name, row in zip(labels, cm):
        print(f"{name:<12} {row[0]:>10} {row[1]:>12} {row[2]:>11}")


if __name__ == "__main__":
    main()
