from flask import Flask, render_template, request, jsonify
import paho.mqtt.client as mqtt
import json
import sqlite3
import urllib.request
import os
from dotenv import load_dotenv

# ------------------ ENV SETUP ------------------
load_dotenv()
api_key = os.getenv("API_KEY")

if not api_key:
    raise ValueError("API_KEY not found in .env")

# ------------------ DATABASE ------------------
conn = sqlite3.connect("data.db", check_same_thread=False)
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gas INTEGER,
    light INTEGER,
    motion INTEGER,
    soil INTEGER,
    temp REAL,
    humidity REAL,
    status TEXT,
    timestamp INTEGER
)
""")
conn.commit()

# ------------------ FLASK ------------------
app = Flask(__name__)

data_store = {
    "timestamp": 0,
    "gas": 0,
    "light": 0,
    "motion": 0,
    "soil": 0,
    "temp": 0,
    "humidity": 0,
    "status": "Waiting..."
}

# ------------------ MQTT ------------------
def on_message(client, userdata, msg):
    global data_store
    try:
        data = json.loads(msg.payload.decode())
        data_store.update(data)

        cursor.execute(
            "INSERT INTO readings (gas, light, motion, soil, temp, humidity, status, timestamp) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                data.get("gas"),
                data.get("light"),
                data.get("motion"),
                data.get("soil"),
                data.get("temp"),
                data.get("humidity"),
                data.get("status"),
                data.get("timestamp")
            )
        )
        conn.commit()

    except Exception as e:
        print("MQTT Error:", e)

client = mqtt.Client()
client.connect("127.0.0.1", 1883, 60)
client.subscribe("home/data")
client.on_message = on_message
client.loop_start()

# ------------------ ROUTES ------------------
@app.route("/")
def index():
    return render_template("index.html", data=data_store)

@app.route("/history")
def history():
    cursor.execute("SELECT * FROM readings ORDER BY id DESC LIMIT 10")
    rows = cursor.fetchall()
    return jsonify(rows)

@app.route("/sensordata")
def sensordata():
    return jsonify(data_store)

# ------------------ AI PREDICTION ------------------
@app.route("/predict", methods=["POST"])
def predict():
    try:
        body = request.get_json() or {}

        temp = body.get("temp", data_store["temp"])
        humidity = body.get("humidity", data_store["humidity"])
        soil = body.get("soil", data_store["soil"])

        prompt = f"""You are an agricultural sensor AI on a field rover. Analyze these 3 sensor readings and predict plant stress level.

Sensor readings:
- Temperature: {temp}°C
- Humidity: {humidity}% RH
- Soil Moisture: {soil}%

Respond ONLY with raw JSON, no markdown, no extra text:
{{
  "stressLevel": "<NONE|LOW|MODERATE|HIGH|CRITICAL>",
  "stressScore": <integer 0-100>,
  "insight": "<one clear sentence explaining the stress situation and its main cause>",
  "triggerFactors": ["<short factor 1>", "<short factor 2>"]
}}"""

        payload = json.dumps({
            "model": "llama-3.3-70b-versatile",
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 400,
            "temperature": 0.3
        }).encode("utf-8")

        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}"
            },
            method="POST"
        )

        with urllib.request.urlopen(req) as resp:
            result = json.loads(resp.read().decode())
            text = result["choices"][0]["message"]["content"].strip()

            # Clean response
            clean = text.replace("```json", "").replace("```", "").strip()

            return jsonify(json.loads(clean))

    except Exception as e:
        print("Predict error:", e)
        print("API key loaded:", bool(api_key))
        return jsonify({"error": str(e)}), 500


# ------------------ MAIN ------------------
if __name__ == "__main__":
    app.run(debug=True)