import random
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.metrics import accuracy_score, mean_absolute_error
from sklearn.model_selection import train_test_split

from app.ai.feature_extractor import calc_paddy_emc, extract_features


def compute_ground_truth(
    temp_air: float,
    rh_in: float,
    temp_obj: float,
    air_quality: float,
    temp_rate: float,
) -> tuple[int, float]:
    """Tính nhãn chuẩn dựa trên tiêu chuẩn bảo quản lúa FAO/ASABE."""
    emc = calc_paddy_emc(temp_air, rh_in)
    delta_t = temp_obj - temp_air

    # Số ngày bảo quản an toàn cơ sở: 120 ngày tại T=25°C, EMC=13.5%
    ssl = 120.0 * (0.5 ** ((emc - 13.5) / 1.1)) * (0.5 ** ((temp_obj - 25.0) / 10.0))

    # Phạt khi có dấu hiệu tự sinh nhiệt (ủ nóng) hoặc khí hô hấp/lên men tăng cao
    if delta_t > 1.5:
        ssl *= max(0.25, 1.0 - 0.18 * (delta_t - 1.5))
    if temp_rate > 0.2:
        ssl *= 0.6
    if air_quality > 800:
        ssl *= max(0.3, 1.0 - (air_quality - 800) / 3000.0)

    ssl = round(max(0.5, min(180.0, ssl)), 1)

    # Phân loại 3 mức rủi ro nấm mốc
    if emc >= 15.8 or ssl <= 10.0 or delta_t >= 3.5 or air_quality >= 1800:
        risk = 2  # DANGER
    elif emc >= 14.0 or ssl <= 30.0 or delta_t >= 1.8 or air_quality >= 900:
        risk = 1  # WARNING
    else:
        risk = 0  # SAFE

    return risk, ssl


def generate_dataset(n_samples: int = 8000, seed: int = 42):
    rng = random.Random(seed)
    X, y_risk, y_ssl = [], [], []

    for i in range(n_samples):
        mode = i % 4
        if mode == 0:
            # Trạng thái kho bình thường / khô ráo
            temp_air = rng.uniform(24.0, 33.0)
            rh_in = rng.uniform(40.0, 68.0)
            temp_obj = temp_air + rng.uniform(-0.8, 0.8)
            air_quality = rng.uniform(180.0, 550.0)
            temp_rate = rng.uniform(-0.05, 0.05)
        elif mode == 1:
            # Chớm ẩm / giao mùa
            temp_air = rng.uniform(28.0, 35.0)
            rh_in = rng.uniform(68.0, 80.0)
            temp_obj = temp_air + rng.uniform(0.2, 2.0)
            air_quality = rng.uniform(500.0, 1100.0)
            temp_rate = rng.uniform(0.0, 0.25)
        elif mode == 2:
            # Ổ ủ nhiệt cục bộ (đổ lẫn lúa mới ẩm)
            temp_air = rng.uniform(30.0, 38.0)
            rh_in = rng.uniform(72.0, 92.0)
            temp_obj = temp_air + rng.uniform(1.8, 5.0)
            air_quality = rng.uniform(900.0, 2600.0)
            temp_rate = rng.uniform(0.15, 0.8)
        else:
            # Phủ ngẫu nhiên toàn miền đo
            temp_air = rng.uniform(20.0, 42.0)
            rh_in = rng.uniform(35.0, 95.0)
            temp_obj = temp_air + rng.uniform(-1.5, 5.5)
            air_quality = rng.uniform(150.0, 3000.0)
            temp_rate = rng.uniform(-0.1, 0.9)

        features = extract_features(temp_air, rh_in, temp_obj, air_quality, temp_rate)
        risk, ssl = compute_ground_truth(temp_air, rh_in, temp_obj, air_quality, temp_rate)

        X.append(features)
        y_risk.append(risk)
        y_ssl.append(ssl)

    return np.array(X), np.array(y_risk), np.array(y_ssl)


def main() -> None:
    print("Generating synthetic ASABE/FAO paddy storage dataset...")
    X, y_risk, y_ssl = generate_dataset(n_samples=8000)

    X_train, X_test, yr_train, yr_test, ys_train, ys_test = train_test_split(
        X, y_risk, y_ssl, test_size=0.2, random_state=42
    )

    clf = RandomForestClassifier(n_estimators=100, max_depth=12, random_state=42, n_jobs=-1)
    clf.fit(X_train, yr_train)
    acc = accuracy_score(yr_test, clf.predict(X_test))

    reg = RandomForestRegressor(n_estimators=100, max_depth=12, random_state=42, n_jobs=-1)
    reg.fit(X_train, ys_train)
    mae = mean_absolute_error(ys_test, reg.predict(X_test))

    model_dir = Path(__file__).resolve().parents[1] / "data" / "models"
    model_dir.mkdir(parents=True, exist_ok=True)

    joblib.dump(clf, model_dir / "mold_classifier.pkl")
    joblib.dump(reg, model_dir / "ssl_regressor.pkl")

    print(f"Training completed! Risk Accuracy: {acc:.2%} | SSL MAE: {mae:.2f} days")
    print(f"Models saved to: {model_dir}")


if __name__ == "__main__":
    main()