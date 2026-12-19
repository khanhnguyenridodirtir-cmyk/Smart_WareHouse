import logging
from pathlib import Path
from typing import Optional

import joblib
import numpy as np

from app.ai.feature_extractor import extract_features

logger = logging.getLogger(__name__)


class MoldPredictor:
    """Suy luận nguy cơ nấm mốc và số ngày an toàn (SSL) từ 8 đặc trưng."""

    def __init__(self, model_dir: Optional[Path] = None) -> None:
        base_dir = model_dir or (Path(__file__).resolve().parents[2] / "data" / "models")
        clf_path = base_dir / "mold_classifier.pkl"
        reg_path = base_dir / "ssl_regressor.pkl"

        if not clf_path.is_file() or not reg_path.is_file():
            raise FileNotFoundError(
                f"ML .pkl models not found in {base_dir}. Run train_ai_model.py first."
            )

        self.clf = joblib.load(clf_path)
        self.reg = joblib.load(reg_path)
        logger.info("Loaded ML models from %s", base_dir)

    def predict(
        self,
        temp_air: float,
        rh_in: float,
        temp_obj: float,
        air_quality: float,
        temp_rate: float = 0.0,
    ) -> tuple[int, float]:
        features = extract_features(temp_air, rh_in, temp_obj, air_quality, temp_rate)
        vec = np.array([features])
        risk = int(self.clf.predict(vec)[0])
        ssl = round(float(self.reg.predict(vec)[0]), 1)
        return risk, max(0.5, ssl)