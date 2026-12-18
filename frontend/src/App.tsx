import { Navigate, NavLink, Route, Routes } from "react-router-dom";
import { Car, LayoutDashboard, LogOut, MapPin, Ticket } from "lucide-react";
import type { ReactNode } from "react";
import { useAuth } from "./auth";
import Login from "./pages/Login";
import Register from "./pages/Register";
import FindParking from "./pages/FindParking";
import ParkingDetails from "./pages/ParkingDetails";
import MyReservations from "./pages/MyReservations";
import Vehicles from "./pages/Vehicles";
import Admin from "./pages/Admin";

function Protected({ children, roles }: { children: ReactNode; roles?: string[] }) {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !roles.includes(user.role)) return <Navigate to="/" replace />;
  return <>{children}</>;
}

export default function App() {
  const { user, logout } = useAuth();
  return (
    <div className="app">
      <header className="topbar">
        <div className="brand"><MapPin size={20} /> Smart Parking</div>
        {user && (
          <nav>
            <NavLink to="/" end><MapPin size={16} /> Find parking</NavLink>
            <NavLink to="/reservations"><Ticket size={16} /> My reservations</NavLink>
            <NavLink to="/vehicles"><Car size={16} /> Vehicles</NavLink>
            {user.role !== "user" && <NavLink to="/admin"><LayoutDashboard size={16} /> {user.role === "admin" ? "Admin" : "Operator"}</NavLink>}
          </nav>
        )}
        {user && (
          <div className="who">
            <span>{user.name} <em className={`role ${user.role}`}>{user.role}</em></span>
            <button className="ghost" onClick={logout}><LogOut size={16} /></button>
          </div>
        )}
      </header>
      <main>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/" element={<Protected><FindParking /></Protected>} />
          <Route path="/parking/:id" element={<Protected><ParkingDetails /></Protected>} />
          <Route path="/reservations" element={<Protected><MyReservations /></Protected>} />
          <Route path="/vehicles" element={<Protected><Vehicles /></Protected>} />
          <Route path="/admin" element={<Protected roles={["admin", "operator"]}><Admin /></Protected>} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </main>
    </div>
  );
}
