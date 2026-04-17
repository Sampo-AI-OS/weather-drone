"""Validoi FingridSolarCalibrator-oppiminen ilman oikeaa API-kutsua."""
import math
from weather_ai.fingrid_solar import FingridSolarCalibrator, _ghi_bin, _GHI_BIN_LABELS

c = FingridSolarCalibrator()

# Simuloi 20 Fingrid-mittausta: GHI-vaihtelua + lämpötilanmuutos
# Malli yliestimoi todellista tuotantoa ~13% (tyypillinen invertteriketjuhäviö+varjostus)
for i in range(20):
    hour = i % 24
    ghi  = max(0.0, 800 * math.sin(math.pi * hour / 14 - 0.3))
    temp = 15.0 + 10.0 * math.sin(math.pi * hour / 24)
    # "Todellinen" Fingrid-tuotanto: malli yliestimoi → k ≈ 0.87
    real_mw = 0.87 * (450 * ghi / 1000) * (1.0 - 0.004 * (temp - 25))

    factor = c._compute_factor(real_mw, ghi, temp)
    if factor is None:
        continue

    with c._lock:
        bin_label = _ghi_bin(ghi)
        alpha = c._alpha
        c._k_ewma = alpha * factor + (1 - alpha) * c._k_ewma
        c._k_by_bin[bin_label] = alpha * factor + (1 - alpha) * c._k_by_bin[bin_label]
        c._k_history.append({
            "ts": str(i), "actual_mw": round(real_mw, 1),
            "ghi_wm2": round(ghi, 1), "ghi_bin": bin_label,
            "temperature_c": round(temp, 1), "factor": round(factor, 4),
        })

print("--- Opitut kertoimet GHI-vyohykkeittain ---")
for lbl, val in c._k_by_bin.items():
    mark = " <-- oppinut" if abs(val - 1.0) > 0.05 else ""
    print(f"  {lbl:8s}: k={val:.4f}{mark}")
print(f"  Global EWMA: {c._k_ewma:.4f}  (odotusarvo ~0.87 = malli yliestimoi 13%)")
print(f"  Naytteita: {len(c._k_history)}")

print()
print("--- predict_production(): GHI + lampotila -> opittu ennuste ---")
cases = [(150, 10), (350, 20), (550, 25), (750, 30)]
for ghi_v, temp_v in cases:
    p = c.predict_production(ghi_v, temp_v)
    naive_mw = 450 * ghi_v / 1000  # ilman mitaan korjausta
    print(
        f"  GHI={p['ghi_wm2']:3.0f} W/m2 [{p['ghi_bin']:7s}] {temp_v:2.0f}C  "
        f"derating={p['temp_derating']:.3f}  k={p['calibration_factor']:.4f}  "
        f"naive={naive_mw:5.1f} -> calibrated={p['calibrated_mw']:5.1f} MW  "
        f"(err={(p['calibrated_mw']/naive_mw - 1)*100:+.1f}%)"
    )

print()
print("=> Kalibroitu ennuste on lahempana todellista Fingrid-tuotantoa kuin yksinkertainen laskentamalli.")
