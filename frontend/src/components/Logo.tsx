import { motion } from "framer-motion";

/** CHA-BAGAN mark: a tea leaf whose midrib is a heartbeat trace (ops + tea garden). */
export function LogoMark({ size = 36, animated = true }: { size?: number; animated?: boolean }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" fill="none" aria-label="CHA-BAGAN OPS AI">
      <defs>
        <linearGradient id="lg-bg" x1="0" y1="0" x2="48" y2="48" gradientUnits="userSpaceOnUse">
          <stop stopColor="#1f9d5c" />
          <stop offset="1" stopColor="#0b4d2c" />
        </linearGradient>
        <linearGradient id="lg-leaf" x1="10" y1="38" x2="38" y2="10" gradientUnits="userSpaceOnUse">
          <stop stopColor="#a3e05a" />
          <stop offset="1" stopColor="#ecfccb" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="46" height="46" rx="13" fill="url(#lg-bg)" />
      <rect x="1.5" y="1.5" width="45" height="45" rx="12.5" stroke="white" strokeOpacity=".18" />
      <path d="M11 37C11 22 21 11 37 11C37 27 27 37 11 37Z" fill="url(#lg-leaf)" fillOpacity=".95" />
      <motion.path
        d="M12 36 L19 29 L22 31 L25 23 L28 27 L36 12"
        stroke="#0b3d22" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" fill="none"
        initial={animated ? { pathLength: 0 } : false} animate={{ pathLength: 1 }}
        transition={{ duration: 1.4, ease: "easeInOut" }}
      />
    </svg>
  );
}

export function LogoFull({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <div className="relative">
        <LogoMark size={36} />
        <span className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full border-2 border-ink-900 bg-good animate-ring" />
      </div>
      {!compact && (
        <div className="leading-tight">
          <div className="text-[15px] font-extrabold tracking-tight text-white">
            CHA-BAGAN <span className="bg-gradient-to-r from-accent-soft to-accent-cyan bg-clip-text text-transparent">OPS AI</span>
          </div>
          <div className="text-[10px] font-medium uppercase tracking-[.16em] text-slate-500">Incident Commander</div>
        </div>
      )}
    </div>
  );
}
