import pandas as pd
import numpy as np
from azure.storage.blob import BlobServiceClient
from azure.core.credentials import AzureNamedKeyCredential
from io import BytesIO
from datetime import datetime

def load_pod_to_pod_dataframe(
    account_name: str = "databricksdts",
    account_key: str = "F5w3vNJswhnZXMv9eMJ1Q0Hu1cHooP/Gx+rsP0ijgYyvs8VE392sW2/xXANPlzfqBkpGwbsVPCaO+AStSLLjzA==",
    container_name: str = "databrickscontainer",
    blob_name: str = "UnityCatalog_Tables.xlsx",
    year_filter: int = 2025,
    output_path: str = "PODtoPOD_Data.xlsx"
) -> pd.DataFrame:
    """
    Descarga un archivo Excel desde Azure Blob Storage,
    filtra y transforma los datos para crear el DataFrame PODtoPOD.

    Guarda el resultado en un archivo Excel intermedio y lo devuelve como DataFrame.

    Returns:
        pd.DataFrame: DataFrame procesado
    """
    # Conexión a Azure Blob Storage
    credential = AzureNamedKeyCredential(account_name, account_key)
    blob_service_client = BlobServiceClient(account_url=f"https://{account_name}.blob.core.windows.net", credential=credential)
    blob_client = blob_service_client.get_blob_client(container=container_name, blob=blob_name)

    # Descargar y leer como DataFrame
    stream = BytesIO()
    download_stream = blob_client.download_blob()
    stream.write(download_stream.readall())
    stream.seek(0)
    df = pd.read_excel(stream)

    # Filtros
    df = df[df["Status"].isin([
        "Delivered", "Completed", "Dispatched",
        "Out For Delivery", "In Transit", "Loading",
        "In Disposition", "Unloading"
    ])]
    df = df[df["PickupDate"].dt.year == year_filter]
    df = df[df["CreatedDate"].dt.year == year_filter]
    df = df[df["Stop_Type"] == "Unique Stop"]
    df = df[df["CarrierFreightCost"] > 0]
    df = df[df["CarrierPay"] > 0]
    df = df[df["CustomerPay"] > 0]
    
    df_shipment=df.copy()
    df_shipment.to_excel("Shipments.xlsx",index=False)

    # Generar columnas necesarias
    df['PODtoPOD'] = df['Origin_Zip'].astype(str).str[:3] + '-' + df['Destination_Zip'].astype(str).str[:3]
    df['ShipmentCount'] = 1

    df.rename(columns={"CreatedDate": "Month, Day, Year of DateNormalized"}, inplace=True)
    df["Month, Day, Year of DateNormalized"] = pd.to_datetime(
        df["Month, Day, Year of DateNormalized"], errors='coerce', dayfirst=True
    )

    today = pd.to_datetime(datetime.today().date())
    df["DateDiff"] = (today - df["Month, Day, Year of DateNormalized"]).dt.days

    # Inicializar columnas y asignar etiquetas por rango de días
    df["AVG30"] = None
    df["AVG60"] = None
    df["AVG90"] = None
    df["AVG365"] = None

    df.loc[df["DateDiff"] <= 30, "AVG30"] = "AVG30"
    df.loc[df["DateDiff"] <= 60, "AVG60"] = "AVG60"
    df.loc[df["DateDiff"] <= 90, "AVG90"] = "AVG90"
    df.loc[df["DateDiff"] <= 365, "AVG365"] = "AVG365"

    df.rename(columns={
        "CarrierFreightCost": "CalculatedFreightCost",
        "Miles": "Actual miles",
        "ClientLoadId": "Shipment number"
    }, inplace=True)

    df = df[df["Actual miles"].notna() & (df["Actual miles"] > 0)]

    df["Margin %"] = ((df["CustomerPay"] - df["CarrierPay"]) / df["CustomerPay"]) * 100

    result_df = df[[
        'PODtoPOD',
        'Month, Day, Year of DateNormalized',
        'Shipment number',
        'DateDiff',
        'AVG30',
        'AVG60',
        'AVG90',
        'AVG365',
        'Margin %',
        'ShipmentCount',
        'Actual miles',
        'CalculatedFreightCost'
    ]].copy()

    # Guardar resultado como archivo intermedio
    result_df.to_excel(output_path, index=False)

    return result_df

# Ejecutable directo para pruebas
if __name__ == "__main__":
    df = load_pod_to_pod_dataframe()
    print("Archivo generado:", df.shape)
