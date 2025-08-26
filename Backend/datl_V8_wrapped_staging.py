import requests
import json
import os
import pandas as pd
from datetime import datetime
from difflib import get_close_matches
import warnings
import aiohttp
import asyncio
import argparse
import time 


warnings.filterwarnings("ignore", message=".*Converting to PeriodArray/Index representation will drop timezone information.*")


ORG_USERNAME = "apietrangelo@dts-freight.com"
ORG_PASSWORD = "Anpi@146514651465"
USER_EMAIL = "manuel.gutierrez@dts-freight.com"

ORG_TOKEN_URL = "https://identity.api.staging.dat.com/access/v1/token/organization"
USER_TOKEN_URL = "https://identity.api.staging.dat.com/access/v1/token/user"
RATE_LOOKUP_URL = "https://analytics.api.staging.dat.com/linehaulrates/v1/lookups"
MCI_URL = "https://analytics.api.staging.dat.com/marketconditions/v1/marketConditionsIndexes"
FORECAST_URL = "https://analytics.api.staging.dat.com/linehaulrates/v1/forecasts/spot"

weeks_limit=52

uscities_df = pd.read_excel("uscities.xlsx")
uscities_grouped = uscities_df.groupby("state_id")["city_ascii"].apply(set).to_dict()

def normalize_city_name(city, state_id):
    city_set = uscities_grouped.get(state_id.upper(), set())
    match = get_close_matches(city.title(), city_set, n=1, cutoff=0.8)
    return match[0] if match else city

def is_token_valid(path):
    if not os.path.exists(path):
        return False
    with open(path) as f:
        data = json.load(f)
        return datetime.utcnow() < datetime.strptime(data["expiresWhen"], "%Y-%m-%dT%H:%M:%S.%fZ")

def get_organization_token():
    path = "auth/latest_org_token.json"
    if is_token_valid(path):
        with open(path) as f:
            return json.load(f)["accessToken"]
    r = requests.post(ORG_TOKEN_URL, json={"username": ORG_USERNAME, "password": ORG_PASSWORD})
    r.raise_for_status()
    token = r.json()
    os.makedirs("auth", exist_ok=True)
    with open(path, "w") as f:
        json.dump(token, f, indent=2)
    return token["accessToken"]

def get_user_token(org_token):
    path = "auth/latest_user_token.json"
    if is_token_valid(path):
        with open(path) as f:
            return json.load(f)["accessToken"]
    headers = {"Authorization": f"Bearer {org_token}", "Content-Type": "application/json"}
    r = requests.post(USER_TOKEN_URL, headers=headers, json={"username": USER_EMAIL})
    r.raise_for_status()
    token = r.json()
    with open(path, "w") as f:
        json.dump(token, f, indent=2)
    return token["accessToken"]


import aiohttp
import asyncio
import argparse
import pandas as pd
from datetime import datetime

# =======================
# ARGUMENTOS
# =======================
def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rate", action="store_true", help="Call fetch_rate")
    parser.add_argument("--rate90", action="store_true", help="Call 90-day rate (optional)")
    parser.add_argument("--contract", action="store_true", help="Call Contract Rate (optional)")
    parser.add_argument("--mci", action="store_true", help="Call MCI")
    parser.add_argument("--monthly", action="store_true", help="Call monthly forecast")
    args = parser.parse_args()
    if not (args.rate or args.rate90 or args.contract or args.mci or args.monthly):
        args.rate = args.rate90 = args.contract = args.mci = args.monthly = True
    return args

# =======================
# FUEL HELPER
# =======================
def calculate_fuel_surcharge(rate, mileage):
    fuel_trip = rate.get("averageFuelSurchargePerTripUsd")
    if rate.get("averageFuelSurchargePerMileUsd") is not None:
        fuel_per_mile = round(rate["averageFuelSurchargePerMileUsd"], 2)
    elif fuel_trip and mileage:
        fuel_per_mile = round(fuel_trip / mileage, 2)
    else:
        fuel_per_mile = 0.37
    fuel_per_trip = round(fuel_trip or (fuel_per_mile * mileage), 2)
    return fuel_per_mile, fuel_per_trip

# =======================
# RATE LOOKUP CONTRACT
# =======================
async def fetch_rate_contract_async(session, user_token, o_city, o_state, d_city, d_state, equipment, skip_fuel=False):
    headers = {"Authorization": f"Bearer {user_token}", "Content-Type": "application/json"}

    for mode in ["strict", "minimum", "fallback"]:
        escalation = {
            "strict": {"escalationType": "SPECIFIC_AREA_TYPE_AND_SPECIFIC_TIME_FRAME", "specificTimeFrame": "7_DAYS", "specificAreaType": "MARKET_AREA"},
            "minimum": {"escalationType": "MINIMUM_AREA_TYPE_AND_MINIMUM_TIME_FRAME", "minimumTimeFrame": "7_DAYS", "minimumAreaType": "MARKET_AREA"},
            "fallback": {"escalationType": "BEST_FIT"},
        }[mode]

        payload = [{
            "origin": {"city": o_city, "stateOrProvince": o_state},
            "destination": {"city": d_city, "stateOrProvince": d_state},
            "rateType": "CONTRACT",
            "equipment": equipment,
            "includeMyRate": False,
            "targetEscalation": escalation,
            "rateTimePeriod": {"rateTense": "CURRENT"}
        }]

        try:
            async with session.post(RATE_LOOKUP_URL, headers=headers, json=payload) as response:
                res = await response.json()
                res = res["rateResponses"][0].get("response", {})
                if "rate" not in res or "perTrip" not in res["rate"]:
                    continue

                rate = res["rate"]
                esc = res["escalation"]
                per_mile = rate.get("perMile", {})
                per_trip = rate["perTrip"]
                mileage = rate["mileage"]

                result = {
                    "origin_city": o_city, "origin_state": o_state,
                    "destination_city": d_city, "destination_state": d_state,
                    "origin_city_corrected": esc["origin"].get("city", o_city),
                    "origin_state_corrected": esc["origin"].get("stateOrProvince", o_state),
                    "destination_city_corrected": esc["destination"].get("city", d_city),
                    "destination_state_corrected": esc["destination"].get("stateOrProvince", d_state),
                    "origin_market_name": esc["origin"]["name"],
                    "destination_market_name": esc["destination"]["name"],
                    "origin_area_type": esc["origin"]["type"],
                    "destination_area_type": esc["destination"]["type"],
                    "market_size": esc.get("marketSize", ""),
                    "timeframe_used": esc.get("timeframe", ""),
                    "mileage": mileage,
                    "rateUsd": round(per_mile.get("rateUsd") or per_trip["rateUsd"] / mileage, 2),
                    "highUsd": round(per_mile.get("highUsd") or per_trip["highUsd"] / mileage, 2),
                    "lowUsd": round(per_mile.get("lowUsd") or per_trip["lowUsd"] / mileage, 2),
                    "reports": rate.get("reports"),
                    "companies": rate.get("companies"),
                    "source": mode
                }

                if not skip_fuel:
                    fuel_per_mile, fuel_per_trip = calculate_fuel_surcharge(rate, mileage)
                    result["fuel_per_mile"] = fuel_per_mile
                    result["fuel_per_trip"] = fuel_per_trip
                    result["total_contract_RateUsd"] = round(per_trip["rateUsd"] + fuel_per_trip, 2)
                    result["total_contract_HighUsd"] = round(per_trip["highUsd"] + fuel_per_trip, 2)
                    result["total_contract_LowUsd"] = round(per_trip["lowUsd"] + fuel_per_trip, 2)

                return result
        except:
            continue
    return None
# =======================
# RATE LOOKUP SPOT
# =======================
async def fetch_rate_async(session, user_token, o_city, o_state, d_city, d_state, equipment, skip_fuel=False):
    headers = {"Authorization": f"Bearer {user_token}", "Content-Type": "application/json"}

    for mode in ["strict", "minimum", "fallback"]:
        escalation = {
            "strict": {"escalationType": "SPECIFIC_AREA_TYPE_AND_SPECIFIC_TIME_FRAME", "specificTimeFrame": "7_DAYS", "specificAreaType": "MARKET_AREA"},
            "minimum": {"escalationType": "MINIMUM_AREA_TYPE_AND_MINIMUM_TIME_FRAME", "minimumTimeFrame": "7_DAYS", "minimumAreaType": "MARKET_AREA"},
            "fallback": {"escalationType": "BEST_FIT"},
        }[mode]

        payload = [{
            "origin": {"city": o_city, "stateOrProvince": o_state},
            "destination": {"city": d_city, "stateOrProvince": d_state},
            "rateType": "SPOT",
            "equipment": equipment,
            "includeMyRate": False,
            "targetEscalation": escalation,
            "rateTimePeriod": {"rateTense": "CURRENT"}
        }]

        try:
            async with session.post(RATE_LOOKUP_URL, headers=headers, json=payload) as response:
                res = await response.json()
                res = res["rateResponses"][0].get("response", {})
                if "rate" not in res or "perTrip" not in res["rate"]:
                    continue

                rate = res["rate"]
                esc = res["escalation"]
                per_mile = rate.get("perMile", {})
                per_trip = rate["perTrip"]
                mileage = rate["mileage"]

                result = {
                    "origin_city": o_city, "origin_state": o_state,
                    "destination_city": d_city, "destination_state": d_state,
                    "origin_city_corrected": esc["origin"].get("city", o_city),
                    "origin_state_corrected": esc["origin"].get("stateOrProvince", o_state),
                    "destination_city_corrected": esc["destination"].get("city", d_city),
                    "destination_state_corrected": esc["destination"].get("stateOrProvince", d_state),
                    "origin_market_name": esc["origin"]["name"],
                    "destination_market_name": esc["destination"]["name"],
                    "origin_area_type": esc["origin"]["type"],
                    "destination_area_type": esc["destination"]["type"],
                    "market_size": esc.get("marketSize", ""),
                    "timeframe_used": esc.get("timeframe", ""),
                    "mileage": mileage,
                    "rateUsd": round(per_mile.get("rateUsd") or per_trip["rateUsd"] / mileage, 2),
                    "highUsd": round(per_mile.get("highUsd") or per_trip["highUsd"] / mileage, 2),
                    "lowUsd": round(per_mile.get("lowUsd") or per_trip["lowUsd"] / mileage, 2),
                    "reports": rate.get("reports"),
                    "companies": rate.get("companies"),
                    "source": mode
                }

                if not skip_fuel:
                    fuel_per_mile, fuel_per_trip = calculate_fuel_surcharge(rate, mileage)
                    result["fuel_per_mile"] = fuel_per_mile
                    result["fuel_per_trip"] = fuel_per_trip
                    result["totalRateUsd"] = round(per_trip["rateUsd"] + fuel_per_trip, 2)
                    result["totalHighUsd"] = round(per_trip["highUsd"] + fuel_per_trip, 2)
                    result["totalLowUsd"] = round(per_trip["lowUsd"] + fuel_per_trip, 2)

                return result
        except:
            continue
    return None
# =======================
# 90-DAY LOOKUP SEPARADO
# =======================
async def fetch_90d_rate_async(session, user_token, o_city, o_state, d_city, d_state, equipment, fuel_per_mile=None):
    headers = {
        "Authorization": f"Bearer {user_token}",
        "Content-Type": "application/json"
    }

    escalation_options = {
        "strict": {
            "escalationType": "SPECIFIC_AREA_TYPE_AND_SPECIFIC_TIME_FRAME",
            "specificTimeFrame": "90_DAYS",
            "specificAreaType": "MARKET_AREA"
        },
        "minimum": {
            "escalationType": "MINIMUM_AREA_TYPE_AND_MINIMUM_TIME_FRAME",
            "minimumTimeFrame": "90_DAYS",
            "minimumAreaType": "MARKET_AREA"
        },
        "fallback": {
            "escalationType": "BEST_FIT"
        }
    }

    for mode in ["strict", "minimum", "fallback"]:
        payload = [{
            "origin": {"city": o_city, "stateOrProvince": o_state},
            "destination": {"city": d_city, "stateOrProvince": d_state},
            "rateType": "SPOT",
            "equipment": equipment,
            "includeMyRate": False,
            "targetEscalation": escalation_options[mode],
            "rateTimePeriod": {"rateTense": "CURRENT"}
        }]

        try:
            async with session.post(RATE_LOOKUP_URL, headers=headers, json=payload) as resp:
                res = await resp.json()
                res = res["rateResponses"][0].get("response", {})
                if "rate" not in res:
                    continue

                rate = res["rate"]
                if "perTrip" not in rate and "perMile" not in rate:
                    continue

                per_mile = rate.get("perMile", {})
                per_trip = rate.get("perTrip", {})
                mileage = rate.get("mileage", 0)

                if fuel_per_mile is None:
                    fuel_per_mile, _ = calculate_fuel_surcharge(rate, mileage)

                fuel_per_trip = round(fuel_per_mile * mileage, 2)

                return {
                    "rateUsd_90d": round(per_mile.get("rateUsd") or per_trip.get("rateUsd", 0) / mileage, 2) if mileage else None,
                    "highUsd_90d": round(per_mile.get("highUsd") or per_trip.get("highUsd", 0) / mileage, 2) if mileage else None,
                    "lowUsd_90d": round(per_mile.get("lowUsd") or per_trip.get("lowUsd", 0) / mileage, 2) if mileage else None,
                    "totalRateUsd_90d": round((per_trip.get("rateUsd", 0) if per_trip else 0) + fuel_per_trip, 2),
                    "totalHighUsd_90d": round((per_trip.get("highUsd", 0) if per_trip else 0) + fuel_per_trip, 2),
                    "totalLowUsd_90d": round((per_trip.get("lowUsd", 0) if per_trip else 0) + fuel_per_trip, 2)
                }

        except Exception:
            continue  # Intenta el siguiente modo

    # Si todos los modos fallan:
    return {
        "rateUsd_90d": None,
        "highUsd_90d": None,
        "lowUsd_90d": None,
        "totalRateUsd_90d": None,
        "totalHighUsd_90d": None,
        "totalLowUsd_90d": None
    }
async def fetch_mci_async(session, token, o_city, o_state, d_city, d_state, equipment):
    headers = {"Authorization": f"Bearer {token}"}

    async def get_score(city, state, direction):
        params = {
            "city": city,
            "stateOrProvince": state,
            "country": "US",
            "direction": direction,
            "areaType": "MARKET_AREA",
            "equipmentCategory": equipment,
            "timeframe": "PREVIOUS_BUSINESS_DAY"
        }
        try:
            async with session.get(MCI_URL, headers=headers, params=params) as resp:
                data = await resp.json()
                return data[0]["summarizedMciScore"] if data else None
        except:
            return None

    origin_outbound = await get_score(o_city, o_state, "OUTBOUND")
    destination_outbound = await get_score(d_city, d_state, "OUTBOUND")

    return {
        "origin_outbound_mci": origin_outbound,
        "destination_outbound_mci": destination_outbound
    }
    
    
async def call_monthly_forecasts_averaged_async(session, token, o_city, o_state, d_city, d_state, miles, fuel_per_mile, equipment, weeks_limit=52):
    headers = {"Authorization": f"Bearer {token}"}
    payload = {
        "origin": {"city": o_city, "stateProv": o_state},
        "destination": {"city": d_city, "stateProv": d_state},
        "equipmentCategory": equipment,
        "forecastPeriod": "52WEEKS"
    }

    try:
        async with session.post(FORECAST_URL, headers=headers, json=payload) as resp:
            forecasts = (await resp.json()).get("forecasts", {})

        if "perMile" in forecasts and forecasts["perMile"]:
            df = pd.DataFrame(forecasts["perMile"][:weeks_limit])
            df["forecastDate"] = pd.to_datetime(df["forecastDate"])
            df["month"] = df["forecastDate"].dt.to_period("M")
            grouped = df.groupby("month").agg({
                "forecastUSD": "mean",
                "mae": lambda x: pd.DataFrame(list(x)).mean(numeric_only=True).to_dict()
            }).reset_index()

            results = []
            for _, row in grouped.iterrows():
                mae = row["mae"]
                results.append({
                    "target_month": str(row["month"]),
                    "forecastUSD": round(row["forecastUSD"], 2),
                    "mae_highUSD": round(mae["highUSD"], 2),
                    "mae_lowUSD": round(mae["lowUSD"], 2),
                    "fuel_forecast_per_mile": round(fuel_per_mile, 2),
                    "linehaul_total_forecastUSD": round(row["forecastUSD"] * miles, 2),
                    "linehaul_total_mae_highUSD": round(mae["highUSD"] * miles, 2),
                    "linehaul_total_mae_lowUSD": round(mae["lowUSD"] * miles, 2),
                    "total_forecastUSD": round((row["forecastUSD"] + fuel_per_mile) * miles, 2),
                    "total_mae_highUSD": round((mae["highUSD"] + fuel_per_mile) * miles, 2),
                    "total_mae_lowUSD": round((mae["lowUSD"] + fuel_per_mile) * miles, 2)
                })
            return results

        elif "perTrip" in forecasts and forecasts["perTrip"]:
            df = pd.DataFrame(forecasts["perTrip"][:weeks_limit])
            df["forecastDate"] = pd.to_datetime(df["forecastDate"])
            df["month"] = df["forecastDate"].dt.to_period("M")
            grouped = df.groupby("month").agg({
                "forecastUSD": "mean",
                "mae": lambda x: pd.DataFrame(list(x)).mean(numeric_only=True).to_dict()
            }).reset_index()

            results = []
            for _, row in grouped.iterrows():
                mae = row["mae"]
                per_mile_avg = round(row["forecastUSD"] / miles, 2)
                results.append({
                    "target_month": str(row["month"]),
                    "forecastUSD": per_mile_avg,
                    "mae_highUSD": round(mae["highUSD"] / miles, 2),
                    "mae_lowUSD": round(mae["lowUSD"] / miles, 2),
                    "fuel_forecast_per_mile": round(fuel_per_mile, 2),
                    "linehaul_total_forecastUSD": round(row["forecastUSD"], 2),
                    "linehaul_total_mae_highUSD": round(mae["highUSD"], 2),
                    "linehaul_total_mae_lowUSD": round(mae["lowUSD"], 2),
                    "total_forecastUSD": round(row["forecastUSD"] + (fuel_per_mile * miles), 2),
                    "total_mae_highUSD": round(mae["highUSD"] + (fuel_per_mile * miles), 2),
                    "total_mae_lowUSD": round(mae["lowUSD"] + (fuel_per_mile * miles), 2)
                })
            return results

        return []
    except:
        return []
    

async def process_lane_async(idx, row, session, user_token, fuel_lookup, args, mci_cache, mci_locks):
    o = row["origin_city"]
    o_st = row["origin_state"]
    d = row["destination_city"]
    d_st = row["destination_state"]
    eq = row.get("equipment_category", "").strip().upper()

    base = {
        "lane_index": idx,
        "origin_city": o,
        "origin_state": o_st,
        "destination_city": d,
        "destination_state": d_st,
        "equipment_category": eq,
        "rate_status": "Skipped",
        "rate90_status": "Skipped",
        "contract_status": "Skipped",
        "mci_status": "Skipped",
        "forecast_status": "Skipped"
    }

    if eq not in ["VAN", "REEFER", "FLATBED"]:
        base["error"] = "Equipo inválido"
        return base, None

    try:
        fuel_per_mile = fuel_lookup.get(eq, 0.37)
        tasks = []

        rate_task = fetch_rate_async(session, user_token, o, o_st, d, d_st, eq, skip_fuel=True) if args.rate or args.rate90 else None
        rate_contract_task = fetch_rate_contract_async(session, user_token, o, o_st, d, d_st, eq, skip_fuel=True) if args.contract else None

        results = await asyncio.gather(
            *(t for t in [rate_task, rate_contract_task] if t),
            return_exceptions=True
        )

        res = {}
        index = 0

        # Rate + Rate90
        if args.rate or args.rate90:
            rate_result = results[index]
            index += 1

            if isinstance(rate_result, Exception):
                base["rate_status"] = "Failed"
                rate_result = {}
            elif not rate_result or "rateUsd" not in rate_result:
                base["rate_status"] = "Empty"
                rate_result = {}
            else:
                base["rate_status"] = "OK"

            if args.rate:
                mileage = rate_result.get("mileage", 0)
                fuel_per_trip = round(fuel_per_mile * mileage, 2)
                rate_result.update({
                    "fuel_per_mile": fuel_per_mile,
                    "fuel_per_trip": fuel_per_trip,
                    "totalRateUsd": round(rate_result.get("rateUsd", 0) * mileage + fuel_per_trip, 2),
                    "totalHighUsd": round(rate_result.get("highUsd", 0) * mileage + fuel_per_trip, 2),
                    "totalLowUsd": round(rate_result.get("lowUsd", 0) * mileage + fuel_per_trip, 2)
                })

            res.update(rate_result or {})

            if args.rate90:
                try:
                    mileage = rate_result.get("mileage", 0)
                    rate90 = await fetch_90d_rate_async(session, user_token, o, o_st, d, d_st, eq, fuel_per_mile)
                    if rate90 and "rateUsd_90d" in rate90:
                        base["rate90_status"] = "OK"
                    else:
                        base["rate90_status"] = "Empty"
                    res.update(rate90 or {})
                except:
                    base["rate90_status"] = "Failed"

        # Rate Contract
        if args.contract:
            rate_contract_result = results[index]
            index += 1

            if isinstance(rate_contract_result, Exception):
                base["contract_status"] = "Failed"
                rate_contract_result = {}
            elif not rate_contract_result or "rateUsd" not in rate_contract_result:
                base["contract_status"] = "Empty"
                rate_contract_result = {}
            else:
                base["contract_status"] = "OK"

            mileage_c = rate_contract_result.get("mileage", 0)
            fuel_per_trip_c = round(fuel_per_mile * mileage_c, 2)
            rate_contract_result.update({
                "fuel_per_mile_contract": fuel_per_mile,
                "fuel_per_trip_contract": fuel_per_trip_c,
                "total_contract_rate": round(rate_contract_result.get("rateUsd", 0) * mileage_c + fuel_per_trip_c, 2),
                "total_contract_high": round(rate_contract_result.get("highUsd", 0) * mileage_c + fuel_per_trip_c, 2),
                "total_contract_low": round(rate_contract_result.get("lowUsd", 0) * mileage_c + fuel_per_trip_c, 2)
            })

            res.update(rate_contract_result or {})

        # MCI optimizado con cache
        if args.mci:
            async def get_cached_mci(city, state, eq):
                key = f"{city.lower()}_{state.lower()}_{eq}"
                async with mci_locks[key]:
                    if key in mci_cache:
                        return mci_cache[key]

                    result = await fetch_mci_async(session, user_token, city, state, city, state, eq)
                    mci_cache[key] = result
                    return result

            try:
                mci_origin = await get_cached_mci(o, o_st, eq)
                mci_dest = await get_cached_mci(d, d_st, eq)

                if mci_origin and mci_dest:
                    base["mci_status"] = "OK"
                    res["origin_outbound_mci"] = mci_origin.get("origin_outbound_mci")
                    res["destination_outbound_mci"] = mci_dest.get("destination_outbound_mci")
                else:
                    base["mci_status"] = "Empty"
            except:
                base["mci_status"] = "Failed"

        # Forecast
        monthly_result = []
        if args.monthly:
            mileage = res.get("mileage", 0)
            if mileage > 0:
                try:
                    await asyncio.sleep(0.15)
                    monthly_result = await call_monthly_forecasts_averaged_async(
                        session, user_token, o, o_st, d, d_st, mileage, fuel_per_mile, eq
                    )
                    if monthly_result:
                        base["forecast_status"] = "OK"
                    else:
                        base["forecast_status"] = "Empty"
                except:
                    base["forecast_status"] = "Failed"

            if not monthly_result:
                monthly_result = [{
                    "target_month": None,
                    "total_forecastUSD": None
                }]

            for m in monthly_result:
                m.update(base)

        return {**base, **res}, monthly_result

    except Exception as e:
        base["error"] = f"Lane failed: {str(e)}"
        if args.monthly:
            return base, [{
                "target_month": None,
                "total_forecastUSD": None,
                **base
            }]
        return base, None



start_time = time.time()

async def main_async():
    args = parse_args()
    start_time = time.time()

    if args.rate90 and not args.rate:
        print("❌ Error: --rate90 requiere que también se especifique --rate")
        return

    org_token = get_organization_token()
    user_token = get_user_token(org_token)

    df_input = pd.read_excel("lanes_input.xlsx")
    df_input["lane_index"] = df_input.index

    from collections import defaultdict
    mci_cache = {}
    mci_locks = defaultdict(asyncio.Lock)

    async with aiohttp.ClientSession() as session:
        # Lookup para fuel fijo
        fuel_lookup = {}
        for eq in ["VAN", "REEFER", "FLATBED"]:
            sample = await fetch_rate_async(session, user_token, "Chicago", "IL", "Atlanta", "GA", eq, skip_fuel=False)
            if sample and "mileage" in sample:
                fuel_lookup[eq] = sample.get("fuel_per_mile", 0.37)
            else:
                fuel_lookup[eq] = 0.37

        if not (args.rate or args.rate90 or args.mci or args.monthly):
            print("ℹ️ No se especificó ningún argumento. Nada que ejecutar.")
            return

        # ✅ Limitar concurrencia máxima a 20 lanes al mismo tiempo
        semaphore = asyncio.Semaphore(20)

        async def limited_process_lane(idx, row, mci_cache, mci_locks):
            async with semaphore:
               
                return await process_lane_async(idx, row, session, user_token, fuel_lookup, args, mci_cache, mci_locks)

        # Crear tareas controladas por el semáforo y pasando el cache
        tasks = [
            limited_process_lane(idx, row, mci_cache, mci_locks)
            for idx, row in df_input.iterrows()
        ]

        completed = await asyncio.gather(*tasks, return_exceptions=True)

        results = []
        results_monthly = []

        for result in completed:
            if isinstance(result, Exception):
                print("❌ Lane lanzó excepción y fue omitida")
                continue
            if result is None:
                print("⚠️ Lane no devolvió resultado")
                continue
            if not isinstance(result, tuple):
                print("⚠️ Resultado inesperado:", result)
                continue

            lane_result, monthly = result
            results.append(lane_result)

            if args.monthly and monthly:
                results_monthly.extend(monthly)

    # Exportar resultados a Excel
    #today = datetime.today().strftime("%Y-%m-%d")
    file_path ="DAT_Rates.xlsx"

    with pd.ExcelWriter(file_path, engine="openpyxl") as writer:
        pd.DataFrame(results).to_excel(writer, sheet_name="Rates", index=False)

        if args.monthly and results_monthly:
            df_monthly = pd.DataFrame(results_monthly)
            df_monthly["target_month"] = pd.to_datetime(df_monthly["target_month"])
            df_monthly["target_month"] = df_monthly["target_month"].dt.strftime("%Y-%m")

            lane_keys = df_monthly[["lane_index", "origin_city", "origin_state", "destination_city", "destination_state"]].drop_duplicates()
            df_valid = df_monthly[df_monthly["total_forecastUSD"].notnull()]

            df_pivot = df_valid.pivot_table(
                index=["lane_index", "origin_city", "origin_state", "destination_city", "destination_state"],
                columns="target_month",
                values="total_forecastUSD",
                aggfunc="mean"
            ).reset_index()

            df_pivot_full = lane_keys.merge(
                df_pivot,
                how="left",
                on=["lane_index", "origin_city", "origin_state", "destination_city", "destination_state"]
            )

            df_pivot_full.columns = ['_'.join(map(str, col)).strip("_") if isinstance(col, tuple) else col for col in df_pivot_full.columns]
            df_pivot_full.to_excel(writer, sheet_name="forecast_pivot", index=False)

    end_time = time.time()
    print(f"⏱️ Tiempo total de ejecución: {round(end_time - start_time, 2)} segundos")

    
if __name__ == "__main__":
    import sys
    import asyncio

    sys.argv = ['datl_V8_wrapped_staging.py'] + sys.argv[1:]
    asyncio.run(main_async())

