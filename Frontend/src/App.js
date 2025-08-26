// App.js
import React from "react";
import UploadForm from "./UploadForm";
import logo from "./assets/logo_direct.png"; // Asegúrate que este archivo existe
import "./App.css";

function App() {
  return (
    <div className="App">
      <img src={logo} alt="Direct Logo" className="logo" />

      <div className="header">
        <h1>RFP Processing Tool</h1>
        <p>Upload your RFP file and select the desired options.</p>
      </div>

      <div className="main-content">
        <h2>Upload RFP Excel File</h2>
        <UploadForm />
      </div>
    </div>
  );
}

export default App;
