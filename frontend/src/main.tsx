import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

// Material 3 type: Figtree (Latin, Google-Sans-like geometric sans) + Readex Pro (Arabic). Both OFL, self-hosted.
import "@fontsource/figtree/400.css";
import "@fontsource/figtree/500.css";
import "@fontsource/figtree/600.css";
import "@fontsource/figtree/700.css";
import "@fontsource/readex-pro/arabic-400.css";
import "@fontsource/readex-pro/arabic-500.css";
import "@fontsource/readex-pro/arabic-600.css";
import "@fontsource/readex-pro/arabic-700.css";

import "@/i18n";
import "@/index.css";
import { App } from "@/App";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
