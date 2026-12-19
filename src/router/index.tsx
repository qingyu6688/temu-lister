import { createHashRouter, Navigate } from "react-router";

import { App } from "@/App";
import { ConnectionPage } from "@/pages/ConnectionPage";
import { ProductsPage } from "@/pages/ProductsPage";
import { RecordsPage } from "@/pages/RecordsPage";
import { TemplatePage } from "@/pages/TemplatePage";

export const router = createHashRouter([
  {
    path: "/",
    element: <App />,
    children: [
      { index: true, element: <ProductsPage /> },
      { path: "templates", element: <TemplatePage /> },
      { path: "connection", element: <ConnectionPage /> },
      { path: "records", element: <RecordsPage /> },
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
]);
