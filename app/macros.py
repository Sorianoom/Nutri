from datetime import date

ACTIVITY_MULTIPLIERS = {
    "sedentario": 1.2,
    "ligero": 1.375,
    "moderado": 1.55,
    "intenso": 1.725,
}

GOAL_KCAL_ADJUSTMENTS = {
    "deficit": 0.8,
    "maintenance": 1.0,
    "surplus": 1.1,
}

FAT_MASS_KCAL_PER_KG = 9300
FAT_KCAL_PER_G = 9
PROTEIN_KCAL_PER_G = 4
CARBS_KCAL_PER_G = 4
FAT_PCT_OF_KCAL = 0.25

# When the real energy balance can be trusted (see compute_real_tdee)
MAX_GAP_DAYS = 35
WINDOW_DAYS = 84
MIN_SPAN_DAYS = 28
MIN_CLOSED_SHARE = 2 / 3


def compute_real_tdee(
    body_metrics: list[dict], plans: list[dict], closed_days: dict[date, float], today: date
) -> float | None:
    """Energy balance of the latest run of measurements: what was eaten plus the fat that went.

    None unless the run is recent, without long gaps and long enough: one odd body fat reading moves
    a two-week stretch by thousands of kcal, and old measurements say nothing about today. Intake is
    the closed days when they cover most of a stretch; otherwise, the plan that started in it.
    """
    run = [m for m in body_metrics if m["measured_on"] <= today]
    if not run or (today - run[-1]["measured_on"]).days > MAX_GAP_DAYS:
        return None

    energy, days_covered = 0.0, 0
    for m1, m2 in zip(run[-2::-1], run[:0:-1], strict=True):  # newest stretch first
        start, end = m1["measured_on"], m2["measured_on"]
        days = (end - start).days
        if days > MAX_GAP_DAYS or (run[-1]["measured_on"] - start).days > WINDOW_DAYS:
            break
        if days <= 0:
            continue
        eaten = [kcal for day, kcal in closed_days.items() if start <= day < end]
        if len(eaten) < days * MIN_CLOSED_SHARE:
            eaten = [p["daily_kcal"] for p in plans if start <= p["valid_from"] < end]
        if not eaten:
            continue
        fat_1 = m1["weight_kg"] * m1["body_fat_pct"] / 100
        fat_2 = m2["weight_kg"] * m2["body_fat_pct"] / 100
        energy += sum(eaten) / len(eaten) * days + (fat_1 - fat_2) * FAT_MASS_KCAL_PER_KG
        days_covered += days
    return energy / days_covered if days_covered >= MIN_SPAN_DAYS else None


def mifflin_st_jeor(age: int, sex: str, height_cm: float, weight_kg: float, activity_level: str) -> float:
    bmr = 10 * weight_kg + 6.25 * height_cm - 5 * age
    bmr += 5 if sex == "M" else -161
    return bmr * ACTIVITY_MULTIPLIERS[activity_level]


def split_macros(tdee: float, goal: str, weight_kg: float) -> dict:
    target_kcal = tdee * GOAL_KCAL_ADJUSTMENTS[goal]
    protein_per_kg = 2.2 if goal == "deficit" else 1.8
    # protein_g y fat_g se redondean primero, y carbs_g se deriva como el
    # resto real de kcal tras ese redondeo. Si en cambio se calculara
    # carbs_g a partir de los valores SIN redondear (como en el borrador
    # original del plan) y luego se redondeara cada macro por separado, la
    # suma de las tres kcal reportadas ya no cuadraria con el kcal objetivo
    # reportado (p.ej. 2000 kcal objetivo -> 704 + 796 + 504 = 2004 kcal,
    # un desfase de 4 kcal que supera la tolerancia del test). Redondear
    # protein_g/fat_g antes de derivar carbs_g garantiza que
    # protein_g*4 + carbs_g*4 + fat_g*9 == kcal exactamente (o con el
    # minimo error de redondeo de carbs_g, < 2 kcal).
    protein_g = round(weight_kg * protein_per_kg)
    fat_g = round((target_kcal * FAT_PCT_OF_KCAL) / FAT_KCAL_PER_G)
    remaining_kcal = target_kcal - protein_g * PROTEIN_KCAL_PER_G - fat_g * FAT_KCAL_PER_G
    carbs_g = round(remaining_kcal / CARBS_KCAL_PER_G)
    return {
        "kcal": round(target_kcal),
        "protein_g": protein_g,
        "carbs_g": carbs_g,
        "fat_g": fat_g,
    }
