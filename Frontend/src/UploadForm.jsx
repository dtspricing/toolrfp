import React, { useState } from "react";
import axios from "axios";

const UploadForm = () => {
  const [file, setFile] = useState(null);
  const [options, setOptions] = useState({
    rate: false,
    rate90: false,
    contract: false,
    mci: false,
    monthly: false,
    loadtruckratios: false,
  });
  const [loading, setLoading] = useState(false);
  const [processingStatus, setProcessingStatus] = useState(null);
  const [progress, setProgress] = useState(0);
  const [downloadUrl, setDownloadUrl] = useState(null);
  const [filename, setFilename] = useState(null);

  const API_BASE_URL = 'https://rfp-processor-app.greentree-8db97030.eastus.azurecontainerapps.io';

  const handleCheckboxChange = (e) => {
    setOptions({ ...options, [e.target.name]: e.target.checked });
  };

  const checkJobStatus = async (jobId) => {
    try {
      const response = await axios.get(`${API_BASE_URL}/status/${jobId}`);
      const status = response.data;

      if (status.status === "completed") {
        // Procesamiento completado
        setProcessingStatus("Completed!");
        setProgress(100);
        setDownloadUrl(status.download_url);
        setFilename(status.filename);
        setLoading(false);

        // Auto-descarga
        const link = document.createElement('a');
        link.href = status.download_url;
        link.setAttribute('download', status.filename);
        document.body.appendChild(link);
        link.click();
        link.parentNode.removeChild(link);

        return true; // Detener polling
      } else if (status.status === "error") {
        // Error en el procesamiento
        setProcessingStatus(`Error: ${status.error}`);
        setLoading(false);
        alert(`Processing failed: ${status.error}`);
        return true; // Detener polling
      } else if (status.status === "processing") {
        // Aún procesando
        setProcessingStatus("Processing your file...");
        setProgress(status.progress || 0);
        return false; // Continuar polling
      } else {
        // Estado desconocido
        setProcessingStatus("Unknown status");
        return false;
      }
    } catch (err) {
      console.error("Error checking status:", err);
      return false; // Continuar intentando
    }
  };

  const startPolling = (jobId) => {
    const pollInterval = setInterval(async () => {
      const shouldStop = await checkJobStatus(jobId);
      if (shouldStop) {
        clearInterval(pollInterval);
      }
    }, 3000); // Consultar cada 3 segundos

    // Timeout de seguridad (10 minutos máximo)
    setTimeout(() => {
      clearInterval(pollInterval);
      if (loading) {
        setLoading(false);
        setProcessingStatus("Timeout - please check manually");
        alert("Processing timeout. The file might still be processing.");
      }
    }, 600000);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!file) {
      alert("Please upload a file.");
      return;
    }

    const formData = new FormData();
    formData.append("file", file);

    const selectedArgs = Object.entries(options)
      .filter(([_, value]) => value)
      .map(([key]) => `--${key}`);

    selectedArgs.forEach((arg) => {
      formData.append("dat_args", arg);
    });

    setLoading(true);
    setDownloadUrl(null);
    setFilename(null);
    setProcessingStatus("Uploading...");
    setProgress(0);

    try {
      // Paso 1: Enviar archivo y recibir job_id
      const response = await axios.post(`${API_BASE_URL}/run`, formData, {
        headers: {
          'Content-Type': 'multipart/form-data',
        },
        timeout: 30000, // Solo 30 segundos para el upload
      });

      if (response.data.job_id) {
        // Paso 2: Iniciar polling del status
        setProcessingStatus("Processing started...");
        startPolling(response.data.job_id);
      } else {
        alert("Error: No job ID received from server");
        setLoading(false);
      }
    } catch (err) {
      console.error("Upload failed:", err);
      setLoading(false);
      setProcessingStatus(null);
      if (err.response?.data?.error) {
        alert(`Upload failed: ${err.response.data.error}`);
      } else {
        alert("Upload failed. Check backend logs and console.");
      }
    }
  };

  return (
    <div>
      <div style={{fontSize: '12px', color: '#666', marginBottom: '10px'}}>
        API URL: {API_BASE_URL}
      </div>

      <form onSubmit={handleSubmit}>
        <input
          type="file"
          accept=".xlsx"
          onChange={(e) => setFile(e.target.files[0])}
        />
        <div>
          <label><input type="checkbox" name="rate" onChange={handleCheckboxChange} /> Rate</label><br />
          <label><input type="checkbox" name="rate90" onChange={handleCheckboxChange} /> 90-Day Rate</label><br />
          <label><input type="checkbox" name="contract" onChange={handleCheckboxChange} /> Contract Rate</label><br />
          <label><input type="checkbox" name="mci" onChange={handleCheckboxChange} /> MCI</label><br />
          <label><input type="checkbox" name="monthly" onChange={handleCheckboxChange} /> Monthly Forecast</label><br />
          <label><input type="checkbox" name="loadtruckratios" onChange={handleCheckboxChange} /> Load-Truck Ratios</label>
        </div>
        <button type="submit" disabled={loading}>
          {loading ? "Processing..." : "Submit"}
        </button>
      </form>

      {processingStatus && (
        <div style={{ marginTop: "1em", padding: "10px", backgroundColor: "#f0f0f0", borderRadius: "5px" }}>
          <div>{processingStatus}</div>
          {progress > 0 && (
            <div style={{ marginTop: "10px" }}>
              <div style={{ width: "100%", backgroundColor: "#ddd", borderRadius: "5px" }}>
                <div style={{
                  width: `${progress}%`,
                  height: "20px",
                  backgroundColor: "#4CAF50",
                  borderRadius: "5px",
                  textAlign: "center",
                  lineHeight: "20px",
                  color: "white"
                }}>
                  {progress}%
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {downloadUrl && (
        <div style={{ marginTop: "1em" }}>
          <a href={downloadUrl} download={filename || "RFP_final_output.xlsx"} target="_blank" rel="noopener noreferrer">
            Download {filename || "Processed File"}
          </a>
        </div>
      )}
    </div>
  );
};

export default UploadForm;