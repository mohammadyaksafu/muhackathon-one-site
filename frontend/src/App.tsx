import { AnimatePresence, motion } from "framer-motion";
import { AuthProvider, useAuth } from "./auth";
import { ToastHost } from "./ui";
import { LangProvider } from "./i18n";
import Login from "./pages/Login";
import Console from "./pages/Console";

function Gate() {
  const { user, loading } = useAuth();
  if (loading)
    return (
      <div className="flex min-h-screen items-center justify-center">
        <motion.div className="h-10 w-10 rounded-full border-2 border-accent/30 border-t-accent"
          animate={{ rotate: 360 }} transition={{ repeat: Infinity, duration: 0.8, ease: "linear" }} />
      </div>
    );
  return (
    <AnimatePresence mode="wait">
      {user ? (
        <motion.div key="console" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
          <Console />
        </motion.div>
      ) : (
        <motion.div key="login" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
          <Login />
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export default function App() {
  return (
    <LangProvider>
      <AuthProvider>
        <ToastHost>
          <Gate />
        </ToastHost>
      </AuthProvider>
    </LangProvider>
  );
}
