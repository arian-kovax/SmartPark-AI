"""Train the stay-duration model and save it to parking_model.joblib."""
from config import DATASET_CSV, MODEL_PATH
from ml import train_and_save

if __name__ == "__main__":
    bundle = train_and_save(MODEL_PATH, DATASET_CSV)
    m = bundle["metrics"]
    print(f"Model saved to {MODEL_PATH} (scikit-learn {bundle['sklearn_version']})")
    print(f"  MAE:            {m['mae_hours']:.3f} h  (purpose-average baseline: {m['baseline_mae_hours']:.3f} h)")
    print(f"  Zone accuracy:  {m['zone_accuracy']:.1%}  (baseline: {m['baseline_zone_accuracy']:.1%})")
    print(f"  Rows:           {m['train_rows']} train / {m['test_rows']} test")
