import { NavLink, Route, Routes } from "react-router-dom";
import OverviewPage from "./pages/OverviewPage";
import EventsPage from "./pages/EventsPage";
import EventDetailsPage from "./pages/EventDetailsPage";

export default function App() {
  return (
    <>
      <div className="topbar">
        <div className="brand">
          <div className="title">Odds Intelligence</div>
          <div className="subtitle">Market monitoring dashboard (read-only)</div>
        </div>
        <div className="nav">
          <NavLink to="/" end className={({ isActive }) => (isActive ? "active" : "")}>
            Overview
          </NavLink>
          <NavLink to="/events" className={({ isActive }) => (isActive ? "active" : "")}>
            Events
          </NavLink>
        </div>
      </div>

      <div className="container">
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/events" element={<EventsPage />} />
          <Route path="/events/:eventId" element={<EventDetailsPage />} />
        </Routes>
      </div>
    </>
  );
}

