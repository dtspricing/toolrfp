
#py -m uvicorn main:app --reload
#http://localhost:8000/docs
#[
#  "--rate",
#  "--mci",
# "--monthly"
#]

import pandas as pd

def generate_final_output_from_pod_data(
    input_path: str = "PODtoPOD_Data.xlsx",
    output_path: str = "Final_Output.xlsx"
) -> pd.DataFrame:
    """
    Lee el archivo PODtoPOD_Data.xlsx, transforma los códigos POD a nivel 2,
    calcula promedios por rangos de días y exporta dos hojas:
    - Output: datos agrupados por PODtoPOD
    - OutputMelted: versión vertical (melted) para análisis dinámico

    Parámetros:
        input_path (str): Ruta del archivo de entrada (por defecto: PODtoPOD_Data.xlsx)
        output_path (str): Ruta del archivo de salida (por defecto: Final_Output.xlsx)

    Retorna:
        pd.DataFrame: DataFrame final agrupado (df_result)
    """

    df_rw = pd.read_excel(input_path)

    # Reducir nivel de detalle en códigos POD
    df_rw[['OriginPOD', 'DestPOD']] = df_rw['PODtoPOD'].str.split('-', n=1, expand=True)
    df_rw['OriginPOD'] = df_rw['OriginPOD'].str.slice(0, 2)
    df_rw['DestPOD'] = df_rw['DestPOD'].str.slice(0, 2)
    df_rw['PODtoPOD'] = df_rw['OriginPOD'] + '-' + df_rw['DestPOD']
    df_rw.drop(columns=["OriginPOD", "DestPOD"], inplace=True)

    # Renombrar columnas
    df_rw.rename(columns={
        "Month, Day, Year of DateNormalized": "date",
        "CalculatedFreightCost": "carrier_total",
        "Actual miles": "miles"
    }, inplace=True)

    df_rw['date'] = pd.to_datetime(df_rw['date'])

    # Condiciones de días
    df_rw["DateDiff"] = df_rw["DateDiff"].astype(float)
    condition_3_days = (0 <= df_rw['DateDiff']) & (df_rw['DateDiff'] <= 3)
    condition_10_days = (0 <= df_rw['DateDiff']) & (df_rw['DateDiff'] <= 10)
    condition_15_days = (0 <= df_rw['DateDiff']) & (df_rw['DateDiff'] <= 15)
    condition_20_days = (0 <= df_rw['DateDiff']) & (df_rw['DateDiff'] <= 20)
    condition_30_days = (0 <= df_rw['DateDiff']) & (df_rw['DateDiff'] <= 30)
    condition_60_days = (0 <= df_rw['DateDiff']) & (df_rw['DateDiff'] <= 60)
    condition_90_days = (0 <= df_rw['DateDiff']) & (df_rw['DateDiff'] <= 90)
    condition_1_year = (0 <= df_rw['DateDiff']) & (df_rw['DateDiff'] <= 200)

    # Agrupación por PODtoPOD
    df_result = df_rw.groupby('PODtoPOD').agg(
        avg_3_days=('carrier_total', lambda x: x[condition_3_days].median()),
        avg_10_days=('carrier_total', lambda x: x[condition_10_days].median()),
        avg_15_days=('carrier_total', lambda x: x[condition_15_days].median()),
        avg_20_days=('carrier_total', lambda x: x[condition_20_days].median()),
        avg_30_days=('carrier_total', lambda x: x[condition_30_days].median()),
        avg_60_days=('carrier_total', lambda x: x[condition_60_days].median()),
        avg_90_days=('carrier_total', lambda x: x[condition_90_days].median()),
        avg_1_year=('carrier_total', lambda x: x[condition_1_year].median())
    ).reset_index()

    # Volver a separar origen/destino para exportar limpio
    df_result[['OriginPOD', 'DestPOD']] = df_result['PODtoPOD'].str.split('-', n=1, expand=True)
    df_result = df_result[[
        'OriginPOD', 'DestPOD', 'PODtoPOD',
        "avg_3_days", "avg_10_days", "avg_15_days",
        'avg_30_days', 'avg_60_days', 'avg_90_days', 'avg_1_year'
    ]]

    # Generar versión vertical para análisis
    id_vars = ['OriginPOD', 'DestPOD', 'PODtoPOD']
    value_vars = [
        "avg_3_days", "avg_10_days", "avg_15_days",
        'avg_30_days', 'avg_60_days', 'avg_90_days', 'avg_1_year'
    ]
    dataset_melted = df_result.melt(
        id_vars=id_vars,
        value_vars=value_vars,
        var_name="PeriodAVG",
        value_name="AVGcost"
    )

    # Guardar a Excel
    with pd.ExcelWriter(output_path) as writer:
        df_result.to_excel(writer, index=False, sheet_name="Output")
        dataset_melted.to_excel(writer, index=False, sheet_name="OutputMelted")

    return df_result

if __name__ == "__main__":
    df_final = generate_final_output_from_pod_data()
    print("Final_Output.xlsx generado correctamente.")
    print(df_final.head())  # Muestra las primeras filas como verificación
