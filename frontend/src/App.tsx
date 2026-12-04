import { AuthProvider, useAuth } from "./auth";
import Login from "./pages/Login";
import Console from "./pages/Console";

function Gate() {
  const { user, loading } = useAuth();
  if (loading) return <div className="flex min-h-screen items-center justify-center text-slate-500 animate-pulse2">loading…</div>;
  return user ? <Console /> : <Login />;
}

export default function App() {
  return (
    <AuthProvider>
      <Gate />
    </AuthProvider>
  );
}
