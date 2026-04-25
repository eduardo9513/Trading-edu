import pandas as pd
from sklearn.ensemble import RandomForestClassifier
import joblib

def train_model():

    df = pd.read_csv("data/training_data.csv")

    X = df.drop(columns=["target"])
    y = df["target"]

    model = RandomForestClassifier(n_estimators=100)
    model.fit(X, y)

    joblib.dump(model, "ml/model.pkl")

    print("✅ Modelo entrenado")