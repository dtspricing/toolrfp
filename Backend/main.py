from fastapi import FastAPI, File, UploadFile, Form
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import shutil
import subprocess
import os
from typing import List
import traceback
import pandas as pd

app = FastAPI()

# Middleware para permitir llamadas desde frontend (React)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.post("/run")
async def run_pipeline(file: UploadFile = File(...), dat_args: List[str] = Form(None)):
    print("✅ Solicitud recibida en /run")

    if not dat_args:
        dat_args = []

    try:
        print("📥 Guardando archivo recibido...")
        with open("RFP_data.xlsx", "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        print("🚀 Ejecutando scripts en orden...")

        subprocess.run(["python", "pod_to_pod_module.py"], check=True)
        print("✅ pod_to_pod_module.py completado")

        subprocess.run(["python", "final_output_module.py"], check=True)
        print("✅ final_output_module.py completado")

        subprocess.run(["python", "orange_section_module.py"], check=True)
        print("✅ orange_section_module.py completado")

        subprocess.run(["python", "City_Proximity_POD_module.py"], check=True)
        print("✅ City_Proximity_POD_module.py completado")

        subprocess.run(["python", "greenscreens_V1_wrapped.py"], check=True)
        print("✅ greenscreens_V1_wrapped.py completado")

        # Separar argumentos si vienen juntos
        args_list = []
        for arg in dat_args:
            if "," in arg:
                args_list.extend(arg.split(","))
            else:
                args_list.append(arg)

        print(f"🛠️ Ejecutando datl_V8_wrapped_staging.py con args: {args_list}")
        command = ["python", "datl_V8_wrapped_staging.py"] + args_list
        subprocess.run(command, check=True)
        print("✅ datl_V8_wrapped_staging.py completado")

        print("📊 Leyendo archivos y combinando resultados...")

        df_greenscreens = pd.read_excel("Greenscreens_API.xlsx")
        df_dat_rates = pd.read_excel("DAT_Rates.xlsx", sheet_name="Rates")
        df_dat_forecast = pd.read_excel("DAT_Rates.xlsx", sheet_name="forecast_pivot")
        df_rfp = pd.read_excel("RFP_details_list(new).xlsx", sheet_name="Sheet1")
        df_rfp["lane_index"] = df_rfp.index

        df_final = df_rfp.merge(df_dat_rates, on="lane_index", how="left")
        df_final = df_final.merge(df_dat_forecast, on="lane_index", how="left")
        df_final = df_final.merge(df_greenscreens, on="lane_index", how="left")

        output_file = "RFP_final_output.xlsx"
        df_final.to_excel(output_file, index=False)
        print(f"✅ Archivo combinado generado: {output_file}")

        return FileResponse(
            output_file,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=output_file
        )

    except subprocess.CalledProcessError as e:
        print("❌ Error en uno de los scripts:", e)
        return JSONResponse(status_code=500, content={"error": f"Error in script: {e.cmd}"})
    except Exception as e:
        print("❌ Error general:", e)
        return JSONResponse(status_code=500, content={"error": str(e), "trace": traceback.format_exc()})

#py -m uvicorn main:app --reload 