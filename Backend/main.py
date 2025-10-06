from fastapi import FastAPI, File, UploadFile, Form, BackgroundTasks
from fastapi.responses import JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from azure.storage.blob import BlobServiceClient, generate_blob_sas, BlobSasPermissions
import shutil
import subprocess
import os
from typing import List
import traceback
import pandas as pd
from datetime import datetime, timedelta
import json
import uuid

app = FastAPI()

# Configuración de entorno
IS_CLOUD = os.getenv("AZURE_EXECUTION", "false").lower() == "true"
STORAGE_CONN = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
TOOLS_CONTAINER = "tools-rfp"
STORAGE_ACCOUNT = "rfpstoragetools"

# Diccionario en memoria para almacenar estado de jobs
jobs_status = {}

# CORS Configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://yellow-wave-05321020f.2.azurestaticapps.net",
        "http://localhost:3000",
        "http://localhost:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"]
)

def download_static_files():
    """Descarga archivos estáticos de blob storage si estamos en nube"""
    if not IS_CLOUD:
        print("Modo local: usando archivos locales")
        return
    
    if not STORAGE_CONN:
        raise ValueError("AZURE_STORAGE_CONNECTION_STRING no está configurado")
    
    print("Modo nube detectado - descargando archivos estáticos...")
    blob_service = BlobServiceClient.from_connection_string(STORAGE_CONN)
    
    static_files = [
        ("RFP_Tool/uscities.xlsx", "uscities.xlsx"),
        ("RFP_Tool/ZIPcode_data.xlsx", "ZIPcode_data.xlsx")
    ]
    
    for blob_path, local_filename in static_files:
        try:
            print(f"Descargando {blob_path}...")
            blob_client = blob_service.get_blob_client(TOOLS_CONTAINER, blob_path)
            
            with open(local_filename, "wb") as f:
                f.write(blob_client.download_blob().readall())
            
            print(f"{local_filename} descargado exitosamente")
        except Exception as e:
            print(f"Error descargando {blob_path}: {e}")
            raise

def process_file_background(job_id: str, input_filename: str, dat_args: List[str]):
    """Procesa el archivo en background"""
    try:
        print(f"[Job {job_id}] Iniciando procesamiento")
        jobs_status[job_id] = {"status": "processing", "progress": 0}
        
        download_static_files()
        jobs_status[job_id]["progress"] = 10
        
        print("📥 Guardando archivo recibido...")
        shutil.copy(input_filename, "RFP_data.xlsx")
        jobs_status[job_id]["progress"] = 15

        print("⚙️ Ejecutando scripts en orden...")

        subprocess.run(["python", "pod_to_pod_module.py"], check=True)
        print("✅ pod_to_pod_module.py completado")
        jobs_status[job_id]["progress"] = 25

        subprocess.run(["python", "final_output_module.py"], check=True)
        print("✅ final_output_module.py completado")
        jobs_status[job_id]["progress"] = 35

        subprocess.run(["python", "orange_section_module.py"], check=True)
        print("✅ orange_section_module.py completado")
        jobs_status[job_id]["progress"] = 45

        subprocess.run(["python", "City_Proximity_POD_module.py"], check=True)
        print("✅ City_Proximity_POD_module.py completado")
        jobs_status[job_id]["progress"] = 60

        subprocess.run(["python", "greenscreens.py"], check=True)
        print("✅ greenscreens.py completado")
        jobs_status[job_id]["progress"] = 70

        args_list = []
        for arg in dat_args:
            if "," in arg:
                args_list.extend(arg.split(","))
            else:
                args_list.append(arg)

        print(f"🔧 Ejecutando datl.py con args: {args_list}")
        command = ["python", "datl.py"] + args_list
        subprocess.run(command, check=True)
        print("✅ datl.py completado")
        jobs_status[job_id]["progress"] = 80

        print("📊 Leyendo archivos y combinando resultados...")

        df_greenscreens = pd.read_excel("Greenscreens_API.xlsx")
        df_dat_rates = pd.read_excel("DAT_Rates.xlsx", sheet_name="Rates")
        
        try:
            df_dat_forecast = pd.read_excel("DAT_Rates.xlsx", sheet_name="forecast_pivot")
        except ValueError:
            df_dat_forecast = pd.DataFrame()
            
        df_rfp = pd.read_excel("RFP_details_list(new).xlsx", sheet_name="Sheet1")
        df_rfp["lane_index"] = df_rfp.index
        
        df_final = df_rfp.merge(df_dat_rates, on="lane_index", how="left")
        
        if not df_dat_forecast.empty:
            df_final = df_final.merge(df_dat_forecast, on="lane_index", how="left")
            
        df_final = df_final.merge(df_greenscreens, on="lane_index", how="left")

        output_file = f"RFP_final_output_{job_id}.xlsx"
        df_final.to_excel(output_file, index=False)
        print(f"💾 Archivo combinado generado: {output_file}")
        jobs_status[job_id]["progress"] = 90

        print("☁️ Subiendo resultado a blob storage...")
        blob_service = BlobServiceClient.from_connection_string(STORAGE_CONN)
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        blob_name = f"RFP_Tool/outputs/RFP_processed_{timestamp}.xlsx"
        
        blob_client = blob_service.get_blob_client(TOOLS_CONTAINER, blob_name)
        
        with open(output_file, "rb") as data:
            blob_client.upload_blob(data, overwrite=True)
        
        print(f"✅ Archivo subido a: {blob_name}")
        
        account_key = None
        for part in STORAGE_CONN.split(';'):
            if 'AccountKey=' in part:
                account_key = part.split('AccountKey=')[1]
                break
        
        if not account_key:
            raise ValueError("No se pudo extraer AccountKey del connection string")
        
        sas_token = generate_blob_sas(
            account_name=STORAGE_ACCOUNT,
            container_name=TOOLS_CONTAINER,
            blob_name=blob_name,
            account_key=account_key,
            permission=BlobSasPermissions(read=True),
            expiry=datetime.utcnow() + timedelta(hours=1)
        )
        
        download_url = f"https://{STORAGE_ACCOUNT}.blob.core.windows.net/{TOOLS_CONTAINER}/{blob_name}?{sas_token}"
        
        print(f"🔗 URL de descarga generada: {download_url}")
        
        jobs_status[job_id] = {
            "status": "completed",
            "progress": 100,
            "download_url": download_url,
            "filename": f"RFP_processed_{timestamp}.xlsx"
        }
        
        print(f"[Job {job_id}] ✅ Completado exitosamente")
        
        # Limpiar archivos temporales
        try:
            os.remove(input_filename)
            os.remove(output_file)
        except:
            pass
            
    except Exception as e:
        error_msg = str(e)
        print(f"[Job {job_id}] ❌ Error: {error_msg}")
        traceback.print_exc()
        jobs_status[job_id] = {
            "status": "error",
            "error": error_msg
        }

@app.options("/run")
async def options_run():
    """Handler para OPTIONS requests (CORS preflight)"""
    return JSONResponse(
        content={"status": "ok"},
        headers={
            "Access-Control-Allow-Origin": "https://yellow-wave-05321020f.2.azurestaticapps.net",
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Allow-Headers": "*",
            "Access-Control-Allow-Credentials": "true"
        }
    )

@app.post("/run")
async def run_pipeline(background_tasks: BackgroundTasks, file: UploadFile = File(...), dat_args: List[str] = Form(None)):
    """Inicia el procesamiento y devuelve job_id inmediatamente"""
    print(f"🚀 Solicitud recibida en /run (Modo: {'CLOUD' if IS_CLOUD else 'LOCAL'})")

    if not dat_args:
        dat_args = []

    try:
        # Generar job_id único
        job_id = str(uuid.uuid4())
        
        # Guardar archivo con nombre único
        input_filename = f"input_{job_id}.xlsx"
        with open(input_filename, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        # Iniciar procesamiento en background
        background_tasks.add_task(process_file_background, job_id, input_filename, dat_args)
        
        # Responder INMEDIATAMENTE
        print(f"📤 Respondiendo con job_id: {job_id}")
        return JSONResponse(
            content={
                "status": "accepted",
                "job_id": job_id,
                "message": "Procesamiento iniciado"
            },
            status_code=202,
            headers={
                "Access-Control-Allow-Origin": "https://yellow-wave-05321020f.2.azurestaticapps.net",
                "Access-Control-Allow-Credentials": "true"
            }
        )
        
    except Exception as e:
        error_msg = str(e)
        print(f"❌ Error al iniciar job: {error_msg}")
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"status": "error", "error": error_msg}
        )

@app.get("/status/{job_id}")
async def get_job_status(job_id: str):
    """Consulta el estado de un job"""
    if job_id not in jobs_status:
        return JSONResponse(
            status_code=404,
            content={"status": "not_found", "error": "Job ID no encontrado"}
        )
    
    return JSONResponse(
        content=jobs_status[job_id],
        headers={
            "Access-Control-Allow-Origin": "https://yellow-wave-05321020f.2.azurestaticapps.net",
            "Access-Control-Allow-Credentials": "true"
        }
    )

@app.get("/health")
async def health():
    return {
        "status": "healthy", 
        "mode": "cloud" if IS_CLOUD else "local",
        "timestamp": datetime.now().isoformat()
    }

@app.get("/")
async def root():
    return {
        "service": "RFP Processor API (Async)",
        "status": "running",
        "endpoints": {
            "health": "/health",
            "process": "/run (POST) - Returns job_id",
            "status": "/status/{job_id} (GET) - Check job status"
        }
    }