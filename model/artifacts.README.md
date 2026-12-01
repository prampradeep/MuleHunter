`model/artifacts/` is created by notebook 05 (or `jobs/retrain_model.py`): `model.json` (XGBoost champion) and
`model_meta.json` (features, reason-code registry, risk bands, MLflow run, pinned Iceberg snapshots).
The model endpoint (`model/predict.py`), batch scoring and the app all load the champion from there.
