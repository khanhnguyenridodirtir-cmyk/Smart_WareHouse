import math


def calc_dew_point(temp_c: float, rh: float) -> float:
    """Tính điểm sương (°C) theo công thức Magnus-Tetens."""
    rh_clamped = max(1.0, min(100.0, rh))
    alpha = ((17.27 * temp_c) / (237.7 + temp_c)) + math.log(rh_clamped / 100.0)
    return (237.7 * alpha) / (17.27 - alpha)


def calc_absolute_humidity(temp_c: float, rh: float) -> float:
    """Tính độ ẩm tuyệt đối (g hơi nước / m3 không khí) để so sánh trong & ngoài kho."""
    rh_clamped = max(0.0, min(100.0, rh))
    sat_vapor_pressure = 6.112 * math.exp((17.67 * temp_c) / (temp_c + 243.5))
    return (sat_vapor_pressure * rh_clamped * 2.1674) / (273.15 + temp_c)


def calc_paddy_emc(temp_c: float, rh: float) -> float:
    """
    Tính độ ẩm cân bằng hạt thóc (% cơ sở ướt) theo phương trình Chung-Pfost (ASABE D245.6).
    Hằng số chuẩn cho lúa thóc: A = 594.61, B = 21.7, C = 35.703
    """
    rh_frac = max(0.05, min(0.98, rh / 100.0))
    t_safe = max(0.0, temp_c)
    term = -((t_safe + 35.703) * math.log(rh_frac)) / 594.61
    emc_dry_basis = -math.log(max(1e-6, term)) / 21.7
    emc_wet_basis = (emc_dry_basis / (1.0 + emc_dry_basis)) * 100.0
    return round(max(5.0, min(30.0, emc_wet_basis)), 2)


def extract_features(
    temp_air: float,
    rh_in: float,
    temp_obj: float,
    air_quality: float,
    temp_rate: float = 0.0,
) -> list[float]:
    """Trích xuất vector 8 tham số đầu vào cho mô hình AI."""
    emc = calc_paddy_emc(temp_air, rh_in)
    delta_t_grain = temp_obj - temp_air
    dew_point = calc_dew_point(temp_air, rh_in)
    dew_point_margin = temp_obj - dew_point

    return [
        float(temp_air),
        float(rh_in),
        float(temp_obj),
        float(air_quality),
        float(emc),
        float(delta_t_grain),
        float(dew_point_margin),
        float(temp_rate),
    ]