import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router-dom";
import { Layout } from "./components/Layout";
import "./index.css";
import { SettingsProvider } from "./lib/settings";
import AccountPage from "./pages/Account";
import AlertsPage from "./pages/Alerts";
import AskPage from "./pages/Ask";
import MoneyTrailPage from "./pages/MoneyTrail";
import NetworkPage from "./pages/Network";
import OverviewPage from "./pages/Overview";
import TrustPage from "./pages/Trust";

const qc = new QueryClient({
  defaultOptions: { queries: { staleTime: 60_000, refetchOnWindowFocus: false, retry: 1 } },
});

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: "/", element: <OverviewPage /> },
      { path: "/alerts", element: <AlertsPage /> },
      { path: "/account", element: <AccountPage /> },
      { path: "/account/:id", element: <AccountPage /> },
      { path: "/network", element: <NetworkPage /> },
      { path: "/network/:id", element: <NetworkPage /> },
      { path: "/money-trail", element: <MoneyTrailPage /> },
      { path: "/money-trail/:id", element: <MoneyTrailPage /> },
      { path: "/trust", element: <TrustPage /> },
      { path: "/ask", element: <AskPage /> },
      { path: "*", element: <OverviewPage /> },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <SettingsProvider>
        <RouterProvider router={router} />
      </SettingsProvider>
    </QueryClientProvider>
  </StrictMode>,
);
