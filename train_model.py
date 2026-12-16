# ================================
# AI Predictive Maintenance Model
# ================================

import pandas as pd
import joblib

from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

# ================================
# Load Dataset
# ================================

df = pd.read_csv("maintenance_training_dataset.csv")

print("Dataset Loaded Successfully\n")

print(df.head())

# ================================
# Check Missing Values
# ================================

print("\nMissing Values\n")

print(df.isnull().sum())

# ================================
# Encode Categorical Columns
# ================================

label_encoders = {}

categorical_columns = [
    "oil_leakage",
    "water_leakage",
    "rust",
    "abnormal_noise",
    "smoke",
    "loose_bolts",
    "physical_damage",
    "fault_type",
    "severity",
    "action_taken"
]

for column in categorical_columns:

    le = LabelEncoder()

    df[column] = le.fit_transform(df[column])

    label_encoders[column] = le

print("\nEncoding Completed")

# ================================
# Features and Target
# ================================

X = df.drop("action_taken", axis=1)

y = df["action_taken"]

# ================================
# Train Test Split
# ================================

X_train, X_test, y_train, y_test = train_test_split(

    X,
    y,
    test_size=0.2,
    random_state=42

)

print("\nTrain Test Split Completed")

# ================================
# Train Random Forest
# ================================

model = RandomForestClassifier(

    n_estimators=100,
    random_state=42

)

model.fit(X_train, y_train)

print("\nModel Training Completed")

# ================================
# Prediction
# ================================

y_pred = model.predict(X_test)

# ================================
# Accuracy
# ================================

accuracy = accuracy_score(y_test, y_pred)

print("\nAccuracy : ", accuracy * 100)

# ================================
# Classification Report
# ================================

print("\nClassification Report\n")

print(classification_report(y_test, y_pred))

# ================================
# Confusion Matrix
# ================================

print("\nConfusion Matrix\n")

print(confusion_matrix(y_test, y_pred))

# ================================
# Save Model
# ================================

joblib.dump(model, "maintenance_model.pkl")

print("\nModel Saved Successfully")

# ================================
# Save Label Encoders
# ================================

joblib.dump(label_encoders, "label_encoders.pkl")

print("Label Encoders Saved")

# ================================
# Save Feature Names
# ================================

joblib.dump(X.columns.tolist(), "feature_columns.pkl")

print("Feature Columns Saved")

print("\nEverything Completed Successfully")