# TODO Day 6 — inference wrapper
# load_model(path) → calibrated pipeline (joblib)
# score(model, features: FeatureVector) → RiskScore
#   - p_default: float (calibrated probability)
#   - risk_grade: A/B/C/D  (thresholds: <0.05=A, <0.10=B, <0.20=C, else D)
#   - discount_bps: int  (from pricing formula — design.md §8.4)
#   - shap_values: dict[feature_name, float]  (top-5 by |value|)
#   - model_hash: str  (from artifact metadata)
