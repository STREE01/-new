import React from "react";
import ReactDOM from "react-dom/client";

import App from "./App.jsx";
import "../../web/styles.css";

document.documentElement.lang = "zh-CN";
document.body.className = "app-scene";
window.__eduforge408ReactMode = true;

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
