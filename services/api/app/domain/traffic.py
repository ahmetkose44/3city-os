"""Sinyalize kavşak hizmet düzeyi (HCM, araç başına kontrol gecikmesi, saniye)."""

LOS_BANDS = [(10, "A"), (20, "B"), (35, "C"), (55, "D"), (80, "E")]


def los(delay_s: float) -> str:
    for limit, grade in LOS_BANDS:
        if delay_s <= limit:
            return grade
    return "F"


# Uyarlanabilir sinyal planının gecikmeyi azaltma oranı. TEMSİLİ: literatürde %10-25 aralığı;
# Malatya için SUMO kalibrasyonu ile ölçülecek.
ADAPTIVE_DELAY_REDUCTION = 0.18


def adaptive_benefit(volume_veh_h: float, delay_s: float, value_of_time_tl_h: float,
                     reduction: float = ADAPTIVE_DELAY_REDUCTION, peak_hours_day: float = 6.0) -> dict:
    saved_s = delay_s * reduction
    veh_hours_day = volume_veh_h * peak_hours_day * saved_s / 3600.0
    # Rölanti yakıt tüketimi ~0,8 L/sa, 2,3 kg CO2/L benzin (ortalama)
    co2_t_year = veh_hours_day * 0.8 * 2.3 * 365 / 1000.0
    return {
        "delay_before_s": round(delay_s, 1),
        "delay_after_s": round(delay_s - saved_s, 1),
        "los_before": los(delay_s),
        "los_after": los(delay_s - saved_s),
        "veh_hours_saved_year": round(veh_hours_day * 365),
        "tl_saved_year": round(veh_hours_day * 365 * value_of_time_tl_h),
        "co2_t_saved_year": round(co2_t_year, 1),
    }
