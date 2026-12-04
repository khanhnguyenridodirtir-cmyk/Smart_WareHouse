import logging
from pathlib import Path
from typing import Optional

import joblib
import numpy as np

from app.ai.feature_extractor import calc_paddy_emc, extract_features

logger = logging.getLogger(__name__)


class MoldPredictor:
    """Suy luận nguy cơ nấm mốc và số ngày an toàn (SSL) từ 8 đặc trưng."""

    def __init__(self, model_dir: Optional[Path] = None) -> None:
        base_dir = model_dir or (Path(__file__).resolve().parents[2] / "data" / "models")
        clf_path = base_dir / "mold_classifier.pkl"
        reg_path = base_dir / "ssl_regressor.pkl"

        self.clf = joblib.load(clf_path) if clf_path.is_file() else None
        self.reg = joblib.load(reg_path) if reg_path.is_file() else None

        if self.clf and self.reg:
            logger.info("Loaded ML models from %s", base_dir)
        else:
            logger.warning("ML .pkl models not found in %s; using physics fallback", base_dir)

    def predict(
        self,
        temp_air: float,
        rh_in: float,
        temp_obj: float,
        air_quality: float,
        temp_rate: float = 0.0,
    ) -> tuple[int, float]:
        features = extract_features(temp_air, rh_in, temp_obj, air_quality, temp_rate)

        if self.clf is not None and self.reg is not None:
            vec = np.array([features])
            risk = int(self.clf.predict(vec)[0])
            ssl = round(float(self.reg.predict(vec)[0]), 1)
            return risk, max(0.5, ssl)

        # Fallback công thức vật lý nếu chưa chạy script train
        emc = calc_paddy_emc(temp_air, rh_in)
        delta_t = temp_obj - temp_air
        ssl = round(max(0.5, min(180.0, 120.0 * (0.5 ** ((emc - 13.5) / 1.1)))), 1)
        if emc >= 15.8 or delta_t >= 3.5:
            risk = 2
        elif emc >= 14.0 or delta_t >= 1.8:
            risk = 1
        else:
            risk = 0
        return risk, ssl