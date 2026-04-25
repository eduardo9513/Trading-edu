import pandas as pd
import joblib
import json
import os
from datetime import datetime, timedelta
from xgboost import XGBClassifier

MODEL_PATH = "ml_model_pro.pkl"
DATASET_PATH = "ml_dataset.csv"
LOGS_PATH = "trading_logs.jsonl"


# =============================
# 🧠 1. FEATURE ENGINEERING PRO
# =============================
def extract_features(trade):
    signal = trade.get("signal", {})
    context = trade

    return {
        "rsi": context.get("rsi", 50),
        "volatility": context.get("volatility", 0),
        "trend": context.get("trend", 0),
        "price": context.get("last_price", 0),

        "confidence": signal.get("confidence", 0),
        "strategy": hash(signal.get("selected_strategy", "none")) % 1000,

        # 🔥 FEATURES DERIVADAS
        "rsi_trend": context.get("rsi", 50) * context.get("trend", 0),
        "vol_price": context.get("volatility", 0) * context.get("last_price", 0),
    }


# =============================
# 📊 2. CONSTRUIR DATASET SOLO
# =============================
def build_dataset():
    if not os.path.exists(LOGS_PATH):
        print("No hay logs para entrenar")
        return None

    rows = []

    with open(LOGS_PATH, "r") as f:
        for line in f:
            try:
                trade = json.loads(line)

                execution = trade.get("execution_result", {})
                pnl = execution.get("pnl")

                # ignorar trades sin resultado
                if pnl is None:
                    continue

                features = extract_features(trade)

                # 🎯 target
                result = 1 if pnl > 0 else 0

                features["result"] = result

                rows.append(features)

            except:
                continue

    if not rows:
        print("Dataset vacío")
        return None

    df = pd.DataFrame(rows)
    df.to_csv(DATASET_PATH, index=False)

    print(f"Dataset creado con {len(df)} trades")

    return df


# =============================
# 🤖 3. ENTRENAMIENTO PRO
# =============================
def train():
    df = build_dataset()

    if df is None or len(df) < 50:
        print("No hay suficientes datos para entrenar")
        return

    X = df.drop("result", axis=1)
    y = df["result"]

    model = XGBClassifier(
        n_estimators=200,
        max_depth=6,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8
    )

    model.fit(X, y)

    joblib.dump(model, MODEL_PATH)

    print("Modelo entrenado correctamente")


# =============================
# 🔁 4. REENTRENAMIENTO INTELIGENTE
# =============================
def should_retrain():
    if not os.path.exists(LOGS_PATH):
        return False

    last_modified = datetime.fromtimestamp(os.path.getmtime(LOGS_PATH))
    now = datetime.now()

    # 🔥 regla: si han pasado 2 días o muchos trades nuevos
    if (now - last_modified) > timedelta(days=2):
        return True

    # contar trades
    with open(LOGS_PATH, "r") as f:
        lines = sum(1 for _ in f)

    if lines > 300:
        return True

    return False


def auto_retrain():
    if should_retrain():
        print("🔁 Reentrenamiento automático activado")
        train()
    else:
        print("Modelo aún actualizado")


# =============================
# 🚀 EJECUCIÓN DIRECTA
# =============================
if __name__ == "__main__":
    auto_retrain()