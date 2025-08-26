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
  });
  const [loading, setLoading] = useState(false);
  const [downloadUrl, setDownloadUrl] = useState(null);

  const handleCheckboxChange = (e) => {
    setOptions({ ...options, [e.target.name]: e.target.checked });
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

    try {
      const response = await axios.post("http://127.0.0.1:8000/run", formData, {
        responseType: "blob",
      });

      const blob = new Blob([response.data], {
        type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      });
      const url = window.URL.createObjectURL(blob);
      setDownloadUrl(url);
    } catch (err) {
      console.error("🚨 Upload failed:", err);
      alert("❌ Upload failed. Check backend logs and console.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      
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
          <label><input type="checkbox" name="monthly" onChange={handleCheckboxChange} /> Monthly Forecast</label>
        </div>
        <button type="submit" disabled={loading}>
          {loading ? "Processing..." : "Submit"}
        </button>
      </form>
      {downloadUrl && (
        <div style={{ marginTop: "1em" }}>
          <a href={downloadUrl} download="RFP_final_output.xlsx"> 
            📥 Download Processed File
          </a>
        </div>
      )}
    </div>
  );
};

export default UploadForm;
