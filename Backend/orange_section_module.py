import pandas as pd
import re
from openpyxl import load_workbook


def generate_orange_section():
    df_shipment = pd.read_excel("Shipments.xlsx")
    wb = load_workbook("RFP_data.xlsx", data_only=True)
    ws = wb["CustomerName"]

    target_company = ws["B1"].value
    print("Company target:", target_company)

    # Crear columna PODtoPOD
    def extract_zip_prefix(zip_code):
        try:
            return str(zip_code).zfill(5)[:2]
        except:
            return "00"

    df_shipment['Origin_Zip_Prefix'] = df_shipment['Origin_Zip'].apply(extract_zip_prefix)
    df_shipment['Destination_Zip_Prefix'] = df_shipment['Destination_Zip'].apply(extract_zip_prefix)
    df_shipment['PODtoPOD'] = df_shipment['Origin_Zip_Prefix'] + "-" + df_shipment['Destination_Zip_Prefix']

    # Normalizar nombres
    df_shipment['CompanyName_Norm'] = df_shipment['CompanyName'].astype(str).str.strip().str.upper()

    def normalize_lane(value):
        if pd.isnull(value):
            return ""
        value = str(value).strip().upper()
        value = re.sub(r"\s*[-–—]\s*", " – ", value)
        value = re.sub(r"\s+", " ", value)
        return value

    df_shipment['Lane_Norm'] = df_shipment['Lane'].apply(normalize_lane)

    # Filtrar por empresa
    target_company = target_company.upper()
    filtered_df = df_shipment[
        (df_shipment['CompanyName_Norm'] == target_company) &
        (pd.to_numeric(df_shipment['CarrierFreightCost'], errors='coerce') > 0) &
        (pd.to_numeric(df_shipment['CustomerFreightCost'], errors='coerce') > 0)
    ].copy()

    filtered_df['CarrierFreightCost'] = pd.to_numeric(filtered_df['CarrierFreightCost'], errors='coerce')
    filtered_df['CustomerFreightCost'] = pd.to_numeric(filtered_df['CustomerFreightCost'], errors='coerce')
    filtered_df['Margin'] = filtered_df['CustomerFreightCost'] - filtered_df['CarrierFreightCost']

    # Agrupaciones
    pod_group = filtered_df.groupby('PODtoPOD').agg(
        HistoricVolume=('ClientLoadId', 'count'),
        HistoricCustomerCost=('CustomerFreightCost', 'median'),
        HistoricCarrierCost=('CarrierFreightCost', 'median')
    ).reset_index()

    pod_group['HistoricMargin'] = (
        (pod_group['HistoricCustomerCost'] - pod_group['HistoricCarrierCost']) /
        pod_group['HistoricCustomerCost']
    ).round(2)

    lane_group = filtered_df.groupby('Lane_Norm').agg(
        HistoricVolume=('ClientLoadId', 'count'),
        HistoricCustomerCost=('CustomerFreightCost', 'median'),
        HistoricCarrierCost=('CarrierFreightCost', 'median')
    ).reset_index().rename(columns={'Lane_Norm': 'Lane'})

    lane_group['HistoricMargin'] = (
        (lane_group['HistoricCustomerCost'] - lane_group['HistoricCarrierCost']) /
        lane_group['HistoricCustomerCost']
    ).round(2)

    lane_to_pod = filtered_df[['Lane_Norm', 'PODtoPOD']].drop_duplicates()
    lane_group = lane_group.merge(lane_to_pod, left_on='Lane', right_on='Lane_Norm', how='left')
    lane_group = lane_group.drop(columns=['Lane_Norm'])

    lane_group = lane_group[['Lane', 'PODtoPOD', 'HistoricVolume', 'HistoricCustomerCost', 'HistoricCarrierCost', 'HistoricMargin']]

    # Guardar resultados
    lane_group.to_excel("Lanes_group.xlsx", index=False)
    pod_group.to_excel("pod_group.xlsx", index=False)

    print("✅ Archivos 'Lanes_group.xlsx' y 'pod_group.xlsx' generados con éxito.")

if __name__ == "__main__":
    generate_orange_section()
