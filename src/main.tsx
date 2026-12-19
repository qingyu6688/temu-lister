import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router/dom";

import { router } from "@/router";

import "@/styles/globals.css";

const container = document.getElementById("root");
if (!container) throw new Error("页面缺少 #root 节点");

createRoot(container).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);
