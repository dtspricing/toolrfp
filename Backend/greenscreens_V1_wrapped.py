import requests
import pandas as pd
from datetime import datetime
import math
import json

# === CONFIGURACIÓN ===
CLIENT_ID = "directtrafficsolutions"
CLIENT_SECRET = "7897a85a-7909-4a75-85b8-a92d48545992"
AUTH_URL = "https://api.greenscreens.ai/v1/auth/token"

FORECAST_URL = "https://api.greenscreens.ai/v3/prediction/batch-rates"
NETWORK_URL = "https://api.greenscreens.ai/v3/prediction/batch-network-rates"

CURRENCY = "USD"
COMMODITY = "Racks"
TAG = "Pro#1234"
PICKUP_DATE = datetime.utcnow().strftime("%Y-%m-%dT13:00:00Z")


# === TOKEN ===
def get_token():
    headers = {"content-type": "application/x-www-form-urlencoded"}
    data = {
        "grant_type": "client_credentials",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET
    }
    resp = requests.post(AUTH_URL, data=data, headers=headers)
    resp.raise_for_status()
    return resp.json()["access_token"]


# === FORMATEADOR DE RESPUESTAS ===
def format_response(responses, prefix):
    formatted = []
    for item in responses:
        distance = item.get("distance", 0)
        low = item.get("lowBuyRate", 0)
        high = item.get("highBuyRate", 0)
        start = item.get("startBuyRate", 0)
        target = item.get("targetBuyRate", 0)
        fuel = item.get("fuelRate", 0)

        formatted.append({
            f"{prefix}_confidence": item.get("confidenceLevel"),
            f"{prefix}_distance": distance,
            f"{prefix}_fuelRate": fuel,
            f"{prefix}_rate_low": low,
            f"{prefix}_rate_high": high,
            f"{prefix}_rate_start": start,
            f"{prefix}_rate_target": target,
            f"{prefix}_total_low": round(low * distance, 2),
            f"{prefix}_total_high": round(high * distance, 2),
            f"{prefix}_total_start": round(start * distance, 2),
            f"{prefix}_total_target": round(target * distance, 2)
        })
    return formatted


# === LLAMADA BATCH CON DEBUG ===
def call_batch_api(token, rows, url, label):
    payload = {
        "requests": [
            {
                "pickupDateTime": PICKUP_DATE,
                "transportType": row["equipment_category"].upper(),
                "stops": [
                    {
                        "order": 0,
                        "country": "US",
                        "city": row["origin_city"],
                        "state": row["origin_state"]
                    },
                    {
                        "order": 1,
                        "country": "US",
                        "city": row["destination_city"],
                        "state": row["destination_state"]
                    }
                ],
                "commodity": COMMODITY,
                "tag": TAG,
                "currency": CURRENCY
            }
            for _, row in rows.iterrows()
        ]
    }

    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    print(f"\n🚀 Enviando batch {label} con {len(payload['requests'])} solicitudes...")
    print("📝 Primer payload de muestra:")
    print(json.dumps(payload["requests"][0], indent=2))

    resp = requests.post(url, json=payload, headers=headers)
    print(f"📥 Status {label}: {resp.status_code}")
    print("📨 Respuesta texto:")
    print(resp.text[:1000])  # Solo los primeros 1000 caracteres

    resp.raise_for_status()

    try:
        return resp.json().get("responses", [])
    except:
        print("⚠️ No se pudo parsear el JSON.")
        return []


# === MAIN ===
def main():
    df = pd.read_excel("lanes_input.xlsx")
    token = get_token()

    batch_size = 1000
    total_batches = math.ceil(len(df) / batch_size)
    all_results = []

    for i in range(total_batches):
        print(f"\n🔁 Procesando batch {i+1}/{total_batches}")
        batch = df.iloc[i * batch_size : (i + 1) * batch_size].copy()
        batch.reset_index(drop=True, inplace=True)

        try:
            forecast_data = call_batch_api(token, batch, FORECAST_URL, "forecast")
            network_data = call_batch_api(token, batch, NETWORK_URL, "network")

            forecast_results = format_response(forecast_data, "forecast")
            network_results = format_response(network_data, "network")

            for j in range(len(batch)):
                row_data = batch.iloc[j].to_dict()
                if j < len(forecast_results):
                    row_data.update(forecast_results[j])
                if j < len(network_results):
                    row_data.update(network_results[j])
                all_results.append(row_data)

        except Exception as e:
            print(f"❌ Error en batch {i+1}: {str(e)}")
            for _, row in batch.iterrows():
                error_row = row.to_dict()
                error_row["error"] = str(e)
                all_results.append(error_row)

    print(f"\n🔢 Total filas generadas: {len(all_results)}")
    if all_results:
        print("🧪 Primer resultado:", all_results[0])
    else:
        print("⚠️ No se generaron resultados.")

    df_final = pd.DataFrame(all_results)
    df_final["lane_index"]=df_final.index
    df_final = df_final[['lane_index','origin_city','origin_state','destination_city','destination_state','forecast_confidence','forecast_total_target','network_confidence','network_total_target']]
    df_final.rename(columns={"forecast_confidence": "Target Confidence","forecast_total_target": "Target Rate","network_confidence": "Network Confidence","network_total_target": "Network Rate"},inplace=True)
    df_final.to_excel("Greenscreens_API.xlsx", index=False)
    print("\n✅ Listo: archivo generado como 'api_output_debug_batch.xlsx'")

if __name__ == "__main__":
    main()


