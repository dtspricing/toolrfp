import time
import pandas as pd
import numpy as np
import time
from geopy.distance import geodesic
import re
from rapidfuzz import fuzz


# ----------- GLOBAL CONFIGURATION ------------
MIN_FUZZY_SCORE = 85
# ---------------------------------------------

# --- Abbreviation Dictionary ---
abbrev_map = {
    "st": "saint", "mt": "mount", "ft": "fort", "n": "north", "s": "south",
    "e": "east", "w": "west", "ne": "northeast", "nw": "northwest",
    "se": "southeast", "sw": "southwest", "hts": "heights", "hgts": "heights",
    "vly": "valley", "ctr": "center", "ctr.": "center", "plz": "plaza",
    "sq": "square", "jct": "junction", "isl": "island", "is": "island",
    "lk": "lake", "rvr": "river", "bch": "beach", "boro": "borough",
    "tpke": "turnpike", "pkwy": "parkway", "hwy": "highway", "expy": "expressway",
    "blvd": "boulevard", "rd": "road", "ave": "avenue", "dr": "drive",
    "ln": "lane", "cir": "circle", "ct": "court", "ter": "terrace",
    "aly": "alley", "fwy": "freeway", "grv": "grove", "hbr": "harbor",
    "mtn": "mountain", "pky": "parkway", "rnch": "ranch", "trl": "trail",
    "vw": "view", "xing": "crossing", "apt": "apartment", "ste": "suite",
    "fl": "floor", "bldg": "building"
}

# --- Abbreviation Expansion ---
def expand_abbreviations(city_name):
    if not isinstance(city_name, str):
        return city_name
    words = re.split(r'\s+', city_name.strip().lower())
    expanded = [abbrev_map.get(word.strip('.'), word) for word in words]
    return ' '.join(expanded).title()

# --- Match and Replace Logic ---
def match_and_replace(city, state_id):
    if not isinstance(city, str) or not isinstance(state_id, str):
        return city, "invalid_input"

    expanded = expand_abbreviations(city)
    state_id = state_id.upper()
    city_dict = uscities_expanded_grouped.get(state_id, {})

    # Try exact match
    for exp_name, clean_name in city_dict.items():
        if exp_name.upper() == expanded.upper():
            return clean_name, "exact"

    # Fuzzy match with best score
    best_candidate = None
    best_score = 0
    for candidate in city_dict.keys():
        score = fuzz.token_sort_ratio(expanded, candidate)
        if score >= MIN_FUZZY_SCORE and score > best_score:
            best_score = score
            best_candidate = candidate

    if best_candidate:
        return city_dict[best_candidate], f"fuzzy_{best_score/100:.2f}"

    return city, "no_match"

# --- Load Input Files ---
df_cities = pd.read_excel("uscities.xlsx")
df_rfplist = pd.read_excel("RFP_data.xlsx")

# Preprocess city names
df_cities["city_expanded"] = df_cities["city"].apply(expand_abbreviations)
uscities_expanded_grouped = df_cities.groupby("state_id").apply(
    lambda x: dict(zip(x["city_expanded"], x["city"]))
).to_dict()

# Save original names
df_rfplist["ORIGIN_ORIGINAL"] = df_rfplist["Origin City"]
df_rfplist["DESTINATION_ORIGINAL"] = df_rfplist["Destination City"]

# Apply matching for origin and destination
for city_col in ["Origin City", "Destination City"]:
    state_col = city_col.replace("City", "State")
    matchtype_col = city_col.replace("City", "MATCH_TYPE")
    df_rfplist[[city_col, matchtype_col]] = df_rfplist.apply(
        lambda row: pd.Series(match_and_replace(row[city_col], row[state_col])),
        axis=1
    )

# Add info about fuzzy replacements
df_rfplist["ORIGIN_REPLACED_FROM"] = df_rfplist.apply(
    lambda row: row["ORIGIN_ORIGINAL"] if isinstance(row["Origin MATCH_TYPE"], str) and row["Origin MATCH_TYPE"].startswith("fuzzy") else None,
    axis=1
)
df_rfplist["DESTINATION_REPLACED_FROM"] = df_rfplist.apply(
    lambda row: row["DESTINATION_ORIGINAL"] if isinstance(row["Destination MATCH_TYPE"], str) and row["Destination MATCH_TYPE"].startswith("fuzzy") else None,
    axis=1
)

# Extract unmatched rows
df_nomatch = df_rfplist[
    (df_rfplist["Origin MATCH_TYPE"] == "no_match") |
    (df_rfplist["Destination MATCH_TYPE"] == "no_match")
]

output_path = "Rfp_Match_Results.xlsx"

with pd.ExcelWriter(output_path, engine="xlsxwriter") as writer:
    df_rfplist.to_excel(writer, sheet_name="RFP_Final", index=False)
    df_nomatch.to_excel(writer, sheet_name="No_Match", index=False)

print(f"✅ Exported to: {output_path}")


lane_input = df_rfplist[[
    "Origin City", "Origin State", "Destination City", "Destination State", "Equipment"
]].copy()

lane_input = lane_input.rename(columns={
    "Origin City": "origin_city",
    "Origin State": "origin_state",
    "Destination City": "destination_city",
    "Destination State": "destination_state",
    "Equipment": "equipment_category"
})

lane_input.to_excel("lanes_input.xlsx", index=False)

#print("✅ lanes_input.xlsx generado correctamente sin afectar df_rfplist.")

df_uscities = pd.read_excel("uscities.xlsx")
df_zipcodes = pd.read_excel("ZIPcode_data.xlsx")

df_rfplist["Origin"] =  df_rfplist['Origin City'] + ',' + df_rfplist['Origin State']
df_rfplist["Destination"] =  df_rfplist['Destination City'] + ',' + df_rfplist['Destination State']
df_rfplist.drop(columns=["Origin City", "Origin State", "Destination City", "Destination State","Equipment"], inplace= True)
df_rfplist['Origin'] = df_rfplist['Origin'].str.upper()
df_rfplist['Destination'] = df_rfplist['Destination'].str.upper()
df_rfplist['Origin'] = df_rfplist['Origin'].str.replace(' ', '')
df_rfplist['Destination'] = df_rfplist['Destination'].str.replace(' ', '')

df_zipcodes.rename(columns= {"Shipmentorigincity/state":"Origin"}, inplace= True)
df_zipcodes["Origin"] = df_zipcodes["Origin"].str.replace(" ","")
df_zipcodes["Origin"] = df_zipcodes["Origin"].str.upper()
df_zipcodes = df_zipcodes.dropna(subset=['OriginPOD'])
df_zipcodes['OriginPOD'] = df_zipcodes['OriginPOD'].str.slice(1, None)
df_zipcodes['OriginPOD'] = df_zipcodes['OriginPOD'].str.slice(0, 2)
df_zipcodes.drop(columns= ["raw_zip", "state_name", "population", "density", "city", "state_id"], inplace= True)

# Crear la columna 'city_state' y hacer los ajustes de formato
df_uscities["city_state"] = df_uscities['city'] + ',' + df_uscities['state_id']
df_uscities.drop(columns=['city', 'city_ascii', 'state_id', 'state_name', 'county_fips', 'county_name',
                          'source', 'military', 'incorporated', 'timezone', 'ranking', 'zips', 'id'], inplace=True)
df_uscities['city_state'] = df_uscities['city_state'].str.upper()
df_uscities['city_state'] = df_uscities['city_state'].str.replace(' ', '')

# Mover la columna 'city_state' al principio
cols = ['city_state'] + [col for col in df_uscities.columns if col != 'city_state']
df_uscities = df_uscities[cols]

# Crear la columna 'city_size' basada en la población
def classify_city_size(population):
    if population > 1000000:
        return 'Very Large'
    elif 300000 <= population <= 999999:
        return 'Large'
    elif 100000 <= population <= 299999:
        return 'Medium'
    else:
        return 'Small'

df_uscities['city_size'] = df_uscities['population'].apply(classify_city_size)

df_zipcodes_unique = df_zipcodes.astype({'OriginPOD': str}).sort_values(by='OriginPOD', ascending=False).drop_duplicates(subset='Origin')
dataset_merged = pd.merge(left = df_rfplist, right= df_zipcodes_unique, how="left", left_on= "Origin", right_on= "Origin")

dataset_merged2 = pd.merge(left= dataset_merged , right= df_zipcodes_unique, how="left" , left_on= "Destination", right_on= "Origin" )
dataset_merged2.rename(columns={"OriginPOD_y":"DestPOD", "OriginPOD_x":"OriginPOD","Origin_x":"Origin" }, inplace= True)
dataset_merged2.drop(columns=["Origin_y"], inplace= True)

dataset_merged2["PODtoPOD"] = dataset_merged2["OriginPOD"] + "-" + dataset_merged2["DestPOD"]

df_rates = pd.read_excel("Final_Output.xlsx")
print(df_rates.columns.tolist())
df_rates.drop(columns=["OriginPOD", "DestPOD"], inplace= True)

final_dataset = pd.merge(left= dataset_merged2 ,right= df_rates,how="left" ,left_on="PODtoPOD" ,right_on="PODtoPOD")
final_dataset.rename(columns= {"OTR Miles\nPC Miler 17.1":"miles_final"}, inplace= True)

df_raw =pd.read_excel("PODtoPOD_Data.xlsx")

df_raw.rename(columns= {"Month, Day, Year of DateNormalized":"date", "CalculatedFreightCost":"carrier_total_raw","Actual miles":"miles_raw"}, inplace= True)

df_raw['date'] = pd.to_datetime(df_raw['date'])
df_raw[['OriginPOD', 'DestPOD']] = df_raw['PODtoPOD'].str.split('-', n=1, expand=True)
df_raw['OriginPOD'] = df_raw['OriginPOD'].str.slice(0, 2)
df_raw['DestPOD'] = df_raw['DestPOD'].str.slice(0, 2)
df_raw['PODtoPOD'] = df_raw['OriginPOD'] + '-' + df_raw['DestPOD']
df_raw.drop(columns= ["OriginPOD", "DestPOD", "ShipmentCount"], inplace= True)
df_raw['count_column'] = 1
df_raw['rate_per_mile'] = df_raw['carrier_total_raw'] / df_raw['miles_raw']

merged_df = pd.merge(final_dataset, df_raw, on='PODtoPOD')
merged_df.rename(columns={"Miles":"miles_final","miles_y":"miles_raw"}, inplace= True)


import pandas as pd

def calculate_average_and_type(row):
    miles = row['miles_final']

    # Check if 'miles_final' is NaN
    if pd.notna(miles):
        miles = int(miles)
        miles_range_50 = range(miles - 50, miles + 51)
        miles_range_100 = range(miles - 100, miles + 101)
        miles_range_200 = range(miles - 200, miles + 201)
        miles_range_900 = range(miles - 900, miles + 901)

        has_values_50 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_50))].shape[0] > 0

        if has_values_50:
            avg_50_carrier = round(merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_50))]['carrier_total_raw'].mean(), 2)
            avg_50_pod_rate_per_mile = round(merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_50))]['rate_per_mile'].mean(), 2)
            return pd.Series({'average_carrier_total': avg_50_carrier, 'average_pod_rate_per_mile': avg_50_pod_rate_per_mile, 'range_type': 'avg50'})

        has_values_100 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_100))].shape[0] > 0

        if has_values_100:
            avg_100_carrier = round(merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_100))]['carrier_total_raw'].mean(), 2)
            avg_100_pod_rate_per_mile = round(merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_100))]['rate_per_mile'].mean(), 2)
            return pd.Series({'average_carrier_total': avg_100_carrier, 'average_pod_rate_per_mile': avg_100_pod_rate_per_mile, 'range_type': 'avg100'})

        has_values_200 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_200))].shape[0] > 0

        if has_values_200:
            avg_200_carrier = round(merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_200))]['carrier_total_raw'].mean(), 2)
            avg_200_pod_rate_per_mile = round(merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_200))]['rate_per_mile'].mean(), 2)
            return pd.Series({'average_carrier_total': avg_200_carrier, 'average_pod_rate_per_mile': avg_200_pod_rate_per_mile, 'range_type': 'avg200'})
        
        has_values_900 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_900))].shape[0] > 0

        if has_values_900:
            avg_900_carrier = round(merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_900))]['carrier_total_raw'].mean(), 2)
            avg_900_pod_rate_per_mile = round(merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_900))]['rate_per_mile'].mean(), 2)
            return pd.Series({'average_carrier_total': avg_900_carrier, 'average_pod_rate_per_mile': avg_900_pod_rate_per_mile, 'range_type': 'Alert'})

    return pd.Series({'average_carrier_total': None, 'average_pod_rate_per_mile': None, 'range_type': None})

final_dataset[['average_carrier_total', 'average_pod_rate_per_mile', 'range_type']] = final_dataset.apply(calculate_average_and_type, axis=1)

import pandas as pd

def calculate_average_margin(row):
    miles = row['miles_final']

    # Check if 'miles_final' is NaN
    if pd.notna(miles):
        miles = int(miles)
        miles_range_50 = range(miles - 50, miles + 51)
        miles_range_100 = range(miles - 100, miles + 101)
        miles_range_200 = range(miles - 200, miles + 201)
        miles_range_900 = range(miles - 900, miles + 901)

        has_values_50 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_50))].shape[0] > 0

        if has_values_50:
            avg_50 = round(merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_50))]['Margin %'].mean())
            return pd.Series({'average_margin': avg_50, 'range_type': 'avg50'})

        has_values_100 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_100))].shape[0] > 0

        if has_values_100:
            avg_100 = round(merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_100))]['Margin %'].mean())
            return pd.Series({'average_margin': avg_100, 'range_type': 'avg100'})

        has_values_200 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_200))].shape[0] > 0

        if has_values_200:
            avg_200 = round(merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_200))]['Margin %'].mean())
            return pd.Series({'average_margin': avg_200, 'range_type': 'avg200'})
        
        has_values_900 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_900))].shape[0] > 0

        if has_values_900:
            avg_900 = round(merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_900))]['Margin %'].mean())
            return pd.Series({'average_margin': avg_900, 'range_type': 'Alert'})
    return pd.Series({'average_margin': None, 'range_type': None})
    
final_dataset[['average_margin', 'range_type']] = final_dataset.apply(calculate_average_margin, axis=1)

final_dataset['average_margin'] = pd.to_numeric(final_dataset['average_margin'], errors='coerce')
final_dataset['average_margin'] = np.where(final_dataset['average_margin'] != 0, final_dataset['average_margin'] / 100, final_dataset['average_margin'])

def calculate_std_deviation_margin(row):
    miles = row['miles_final']

    # Check if 'miles_final' is NaN 
    if pd.notna(miles):
        miles = int(miles)
        miles_range_50 = range(miles - 50, miles + 51)
        miles_range_100 = range(miles - 100, miles + 101)
        miles_range_200 = range(miles - 200, miles + 201)
        miles_range_900 = range(miles - 900, miles + 901)

        has_values_50 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_50))].shape[0] > 0

        if has_values_50:
            values_50 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_50))]['Margin %']
            std_dev_50 = values_50.std()
            std_dev_50 = round(std_dev_50, 2) if not np.isnan(std_dev_50) else np.nan
            return pd.Series({'std_deviation_margin': std_dev_50, 'range_type': 'std_dev_50'})

        has_values_100 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_100))].shape[0] > 0

        if has_values_100:
            values_100 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_100))]['Margin %']
            std_dev_100 = values_100.std()
            std_dev_100 = round(std_dev_100, 2) if not np.isnan(std_dev_100) else np.nan
            return pd.Series({'std_deviation_margin': std_dev_100, 'range_type': 'std_dev_100'})

        has_values_200 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_200))].shape[0] > 0

        if has_values_200:
            values_200 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_200))]['Margin %']
            std_dev_200 = values_200.std()
            std_dev_200 = round(std_dev_200, 2) if not np.isnan(std_dev_200) else np.nan
            return pd.Series({'std_deviation_margin': std_dev_200, 'range_type': 'std_dev_200'})
        
        has_values_900 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_900))].shape[0] > 0

        if has_values_900:
            values_900 = merged_df[(merged_df['PODtoPOD'] == row['PODtoPOD']) & (merged_df['miles_raw'].isin(miles_range_900))]['Margin %']
            std_dev_900 = values_900.std()
            std_dev_900 = round(std_dev_900, 2) if not np.isnan(std_dev_900) else np.nan
            return pd.Series({'std_deviation_margin': std_dev_900, 'range_type': 'Alert'})

    return pd.Series({'std_deviation_margin': None, 'range_type': None})

final_dataset[['std_deviation_margin', 'range_type']] = final_dataset.apply(calculate_std_deviation_margin, axis=1)
final_dataset['std_deviation_margin'] = pd.to_numeric(final_dataset['std_deviation_margin'], errors='coerce')
final_dataset['std_deviation_margin'] = np.where(final_dataset['std_deviation_margin'] != 0, final_dataset['std_deviation_margin'] / 100, final_dataset['std_deviation_margin'])



def calculate_count_and_type(row):
    miles = row['miles_final']
    PODtoPOD = row['PODtoPOD']

    # Check if 'miles_final' and 'PODtoPOD' are not NaN
    if pd.notna(miles) and pd.notna(PODtoPOD):
        miles = int(miles)
        miles_range_50 = range(miles - 50, miles + 51)
        miles_range_100 = range(miles - 100, miles + 101)
        miles_range_200 = range(miles - 200, miles + 201)
        miles_range_900 = range(miles - 900, miles + 901)

        # Suma total sin tener en cuenta el rango
        total_count_without_range = df_raw[(df_raw['PODtoPOD'] == PODtoPOD)]['count_column'].sum()

        sum_50 = df_raw[(df_raw['PODtoPOD'] == PODtoPOD) & (df_raw['miles_raw'].isin(miles_range_50))]['count_column'].sum()
        if sum_50 > 0:
            return pd.Series({'count_carrier_total': sum_50, 'range_type': 'miles_50', 'total_count_without_range': total_count_without_range})

        sum_100 = df_raw[(df_raw['PODtoPOD'] == PODtoPOD) & (df_raw['miles_raw'].isin(miles_range_100))]['count_column'].sum()
        if sum_100 > 0:
            return pd.Series({'count_carrier_total': sum_100, 'range_type': 'miles_100', 'total_count_without_range': total_count_without_range})

        sum_200 = df_raw[(df_raw['PODtoPOD'] == PODtoPOD) & (df_raw['miles_raw'].isin(miles_range_200))]['count_column'].sum()
        if sum_200 > 0:
            return pd.Series({'count_carrier_total': sum_200, 'range_type': 'miles_200', 'total_count_without_range': total_count_without_range})
        
        sum_900 = df_raw[(df_raw['PODtoPOD'] == PODtoPOD) & (df_raw['miles_raw'].isin(miles_range_900))]['count_column'].sum()
        if sum_900 > 0:
            return pd.Series({'count_carrier_total': sum_900, 'range_type': 'Alert', 'total_count_without_range': total_count_without_range})

    return pd.Series({'count_carrier_total': None, 'range_type': None, 'total_count_without_range': None})

final_dataset[['count_carrier_total', 'range_type', 'total_count_without_range']] = final_dataset.apply(calculate_count_and_type, axis=1)
final_dataset['DTS_target_rate'] = final_dataset['miles_final'] * final_dataset['average_pod_rate_per_mile']

org_det = final_dataset.merge(df_uscities, how='left', left_on='Origin', right_on='city_state')
org_det.drop(columns=['city_state'], inplace=True)

dest_det = final_dataset.merge(df_uscities, how='left', left_on='Destination', right_on='city_state')
dest_det.drop(columns=['city_state'], inplace=True)

# Renombrar las columnas específicas en org_det y dest_det
org_det_renamed = org_det.rename(columns={
    'lat': 'Origin_lat',
    'lng': 'Origin_lng',
    'population': 'Origin_population',
    'density': 'Origin_density',
    'city_size': 'Origin_city_size'
})

dest_det_renamed = dest_det.rename(columns={
    'lat': 'Destination_lat',
    'lng': 'Destination_lng',
    'population': 'Destination_population',
    'density': 'Destination_density',
    'city_size': 'Destination_city_size'
})

# Identificar y eliminar duplicados en los datasets originales antes del merge
org_det_renamed = org_det_renamed.drop_duplicates(subset=['miles_final', 'Origin', 'Destination', 'OriginPOD', 'Origin key_x',
                                                          'DestPOD', 'Origin key_y', 'PODtoPOD', 'avg_3_days', 'avg_10_days',
                                                          'avg_15_days', 'avg_30_days', 'avg_60_days', 'avg_90_days',
                                                          'avg_1_year', 'average_carrier_total', 'average_pod_rate_per_mile',
                                                          'range_type', 'average_margin', 'std_deviation_margin',
                                                          'count_carrier_total', 'total_count_without_range', 'DTS_target_rate'])

dest_det_renamed = dest_det_renamed.drop_duplicates(subset=['miles_final', 'Origin', 'Destination', 'OriginPOD', 'Origin key_x',
                                                            'DestPOD', 'Origin key_y', 'PODtoPOD', 'avg_3_days', 'avg_10_days',
                                                            'avg_15_days', 'avg_30_days', 'avg_60_days', 'avg_90_days',
                                                            'avg_1_year', 'average_carrier_total', 'average_pod_rate_per_mile',
                                                            'range_type', 'average_margin', 'std_deviation_margin',
                                                            'count_carrier_total', 'total_count_without_range', 'DTS_target_rate'])

# Hacer un merge de org_det_renamed y dest_det_renamed usando 'left' y evitando duplicados
org_dest_det = pd.merge(
    org_det_renamed,
    dest_det_renamed,
    on=['miles_final', 'Origin', 'Destination', 'OriginPOD', 'Origin key_x',
        'DestPOD', 'Origin key_y', 'PODtoPOD', 'avg_3_days', 'avg_10_days',
        'avg_15_days', 'avg_30_days', 'avg_60_days', 'avg_90_days',
        'avg_1_year', 'average_carrier_total', 'average_pod_rate_per_mile',
        'range_type', 'average_margin', 'std_deviation_margin',
        'count_carrier_total', 'total_count_without_range', 'DTS_target_rate'],
    how='left'
)

# Eliminar posibles duplicados después del merge
org_dest_det = org_dest_det.drop_duplicates()

# Filtrar las ciudades de tamaño "Very Large", "Large", "Medium"
large_medium_cities = df_uscities[df_uscities['city_size'].isin(['Very Large', 'Large', 'Medium'])]

# Función para encontrar la ciudad más cercana de las categorías "Very Large", "Large" o "Medium"
def find_closest_city(lat, lon, large_cities_df):
    closest_city = None
    closest_city_size = None
    min_distance = float('inf')
    
    for _, row in large_cities_df.iterrows():
        city_lat = row['lat']
        city_lon = row['lng']
        distance = geodesic((lat, lon), (city_lat, city_lon)).miles
        
        if distance < min_distance:
            min_distance = distance
            closest_city = row['city_state']
            closest_city_size = row['city_size']
    
    return closest_city, closest_city_size, min_distance

# Añadir nuevas columnas para la ciudad más cercana, la distancia y el tamaño de la ciudad en org_dest_det
org_dest_det['Origin_Closest_City'] = None
org_dest_det['Origin_Distance_to_Closest_City'] = None
org_dest_det['Origin_Closest_City_Size'] = None

org_dest_det['Destination_Closest_City'] = None
org_dest_det['Destination_Distance_to_Closest_City'] = None
org_dest_det['Destination_Closest_City_Size'] = None

# Iterar sobre las filas de org_dest_det para encontrar la ciudad más cercana tanto para origen como destino
for index, row in org_dest_det.iterrows():
    # Calcular para el origen
    origin_lat = row['Origin_lat']
    origin_lon = row['Origin_lng']
    
    if pd.notnull(origin_lat) and pd.notnull(origin_lon):
        closest_city, closest_city_size, min_distance = find_closest_city(origin_lat, origin_lon, large_medium_cities)
        org_dest_det.at[index, 'Origin_Closest_City'] = closest_city
        org_dest_det.at[index, 'Origin_Distance_to_Closest_City'] = min_distance
        org_dest_det.at[index, 'Origin_Closest_City_Size'] = closest_city_size

    # Calcular para el destino
    dest_lat = row['Destination_lat']
    dest_lon = row['Destination_lng']
    
    if pd.notnull(dest_lat) and pd.notnull(dest_lon):
        closest_city, closest_city_size, min_distance = find_closest_city(dest_lat, dest_lon, large_medium_cities)
        org_dest_det.at[index, 'Destination_Closest_City'] = closest_city
        org_dest_det.at[index, 'Destination_Distance_to_Closest_City'] = min_distance
        org_dest_det.at[index, 'Destination_Closest_City_Size'] = closest_city_size

# El dataset org_dest_det ahora contiene toda la información de origen y destino,
# incluyendo las ciudades más cercanas, la distancia a ellas y el tamaño de las ciudades

# Realizar un merge de final_dataset y org_dest_det, manteniendo las filas del final_dataset
final_combined = pd.merge(
    final_dataset,
    org_dest_det,
    on=['miles_final', 'Origin', 'Destination', 'OriginPOD', 'Origin key_x',
        'DestPOD', 'Origin key_y', 'PODtoPOD', 'avg_3_days', 'avg_10_days',
        'avg_15_days', 'avg_30_days', 'avg_60_days', 'avg_90_days',
        'avg_1_year', 'average_carrier_total', 'average_pod_rate_per_mile',
        'range_type', 'average_margin', 'std_deviation_margin',
        'count_carrier_total', 'total_count_without_range', 'DTS_target_rate'],
    how='left'
)

# Añadir las columnas que faltan en final_dataset desde org_dest_det
columns_to_add = [col for col in org_dest_det.columns if col not in final_dataset.columns]
final_combined = final_combined.reindex(columns=list(final_dataset.columns) + columns_to_add)
final_combined['Lane']=final_combined['Origin']+'-'+final_combined['Destination']
final_combined['HistoricCustomerCostMinusNewRate']=None
final_combined.drop(columns=['Origin_lat', 'Origin_lng', 'Origin_population', 'Origin_density', 'Destination_lat', 'Destination_lng', 'Destination_population', 'Destination_density'], inplace=True)
final_combined['Origin_Distance_to_Closest_City'] = final_combined['Origin_Distance_to_Closest_City'].fillna(1).round().astype('Int64')
final_combined['Destination_Distance_to_Closest_City'] = final_combined['Destination_Distance_to_Closest_City'].fillna(1).round().astype('Int64')


# ------------------------------
# Origin Score
# ------------------------------
cond_origin = [
    (final_combined["Origin_Closest_City_Size"] == "Very Large") & (final_combined["Origin_Distance_to_Closest_City"] <= 25),
    (final_combined["Origin_Closest_City_Size"] == "Very Large") & (final_combined["Origin_Distance_to_Closest_City"] <= 50),
    (final_combined["Origin_Closest_City_Size"] == "Large") & (final_combined["Origin_Distance_to_Closest_City"] <= 25),
    (final_combined["Origin_Closest_City_Size"] == "Large") & (final_combined["Origin_Distance_to_Closest_City"] <= 50),
    (final_combined["Origin_Closest_City_Size"] == "Medium") & (final_combined["Origin_Distance_to_Closest_City"] <= 25),
    (final_combined["Origin_Closest_City_Size"] == "Medium") & (final_combined["Origin_Distance_to_Closest_City"] <= 50),
]

val_origin = [3, 2, 2.5, 1.5, 1.5, 1]
final_combined["OriginScore"] = np.select(cond_origin, val_origin, default=-1)

# ------------------------------
# Destination Score
# ------------------------------
cond_dest = [
    (final_combined["Destination_Closest_City_Size"] == "Very Large") & (final_combined["Destination_Distance_to_Closest_City"] <= 25),
    (final_combined["Destination_Closest_City_Size"] == "Very Large") & (final_combined["Destination_Distance_to_Closest_City"] <= 50),
    (final_combined["Destination_Closest_City_Size"] == "Large") & (final_combined["Destination_Distance_to_Closest_City"] <= 25),
    (final_combined["Destination_Closest_City_Size"] == "Large") & (final_combined["Destination_Distance_to_Closest_City"] <= 50),
    (final_combined["Destination_Closest_City_Size"] == "Medium") & (final_combined["Destination_Distance_to_Closest_City"] <= 25),
    (final_combined["Destination_Closest_City_Size"] == "Medium") & (final_combined["Destination_Distance_to_Closest_City"] <= 50),
]

val_dest = [4, 3, 3, 2, 2, 1.5]
final_combined["DestinationScore"] = np.select(cond_dest, val_dest, default=-2)

# ------------------------------
# Total Score
# ------------------------------
final_combined["City_Proximity_Health"] = final_combined["OriginScore"] + final_combined["DestinationScore"]

final_combined.drop(columns=['OriginScore', 'DestinationScore'])


# 1. Asegurarse de que la columna 'Lane' existe en ambos
lane_group=pd.read_excel("Lanes_group.xlsx")
pod_group=pd.read_excel("pod_group.xlsx")
# 2. Primer merge por 'Lane'
merged_lane = final_combined.merge(
    lane_group,
    on="Lane",
    how="left",
    suffixes=("", "_lane")
)

# 3. Identificar filas que no hicieron match (donde algo de lane_group sea NaN)
# Cambia 'nombre_columna_clave' por alguna que venga de lane_group (ej. 'ShipmentCount' o 'Margin %')
missing = merged_lane[merged_lane["HistoricCustomerCost"].isna()].copy()
matched = merged_lane[~merged_lane.index.isin(missing.index)]

# 4. Segundo merge por 'PODtoPOD' con pod_group
merged_pod = missing.drop(columns=[col for col in pod_group.columns if col in missing.columns and col != "PODtoPOD"], errors="ignore")
merged_pod = merged_pod.merge(
    pod_group,
    on="PODtoPOD",
    how="left",
    suffixes=("", "_pod")
)

# 5. Combinar ambas partes
final_combined_full = pd.concat([matched, merged_pod], ignore_index=True)
# Reordenar las columnas en final_combined
column_order = ['Lane','miles_final', 'Origin', 'Destination', 'OriginPOD', 'Origin key_x',
                'DestPOD', 'Origin key_y', 'PODtoPOD', 'avg_3_days', 'avg_10_days',
                'avg_15_days', 'avg_30_days', 'avg_60_days', 'avg_90_days',
                'avg_1_year', 'average_carrier_total','HistoricVolume','HistoricMargin',
                'HistoricCustomerCost', 'HistoricCarrierCost','HistoricCustomerCostMinusNewRate',
                'average_pod_rate_per_mile',
                'range_type', 'average_margin', 'std_deviation_margin',
                'count_carrier_total', 'total_count_without_range', 'DTS_target_rate',
                'Origin_city_size', 'Origin_Closest_City',
                'Origin_Distance_to_Closest_City', 'Origin_Closest_City_Size', 'Destination_city_size',
                'Destination_Closest_City', 'Destination_Distance_to_Closest_City',
                'Destination_Closest_City_Size','City_Proximity_Health']
final_combined_full = final_combined_full[column_order]


#Merge con el orange section para tener 1 solo output

RFP_details_list = final_combined_full.copy()
output_file = 'RFP_details_list(new).xlsx'  # Actualiza con tu ruta de salida deseada
RFP_details_list.to_excel(output_file, index=False)