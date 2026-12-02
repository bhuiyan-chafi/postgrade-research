import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import Dashboard from "./pages/Dashboard";
import DevicesLinks from "./pages/DevicesLinks";
import Lightpaths from "./pages/Lightpaths";
import Topology from "./pages/Topology";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<Dashboard />} />
          <Route path="/topology" element={<Topology />} />
          <Route path="/devices-links" element={<DevicesLinks />} />
          <Route path="/lightpaths" element={<Lightpaths />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
