import { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { Cpu, Pause, Play, ShieldCheck, ArrowRight } from 'lucide-react';
import RoboticsScene from '../three/RoboticsScene';

interface RoboticsBootScreenProps {
  onComplete: () => void;
}

const BOOT_STAGES = [
  { threshold: 0, label: '01 // ACTUATING 6-DOF SERVO JOINTS' },
  { threshold: 22, label: '02 // ALIGNING DUAL-AXIS OPTICAL GIMBAL' },
  { threshold: 48, label: '03 // CALIBRATING LIDAR VOLUMETRIC SCANNER' },
  { threshold: 72, label: '04 // MOUNTING CONVLSTM SPATIO-TEMPORAL ENGINE' },
  { threshold: 92, label: '05 // DEFENSE MATRIX ONLINE // READY' },
];

export default function RoboticsBootScreen({
  onComplete,
}: RoboticsBootScreenProps) {
  const [progress, setProgress] = useState(0);
  const [paused, setPaused] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(false);
  const completedRef = useRef(false);

  // Detect prefers-reduced-motion preference
  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    setReducedMotion(mq.matches);
    const onChange = (e: MediaQueryListEvent) => setReducedMotion(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  // Advance boot progress cleanly over ~3.2s (faster if reduced-motion)
  useEffect(() => {
    if (paused) return;

    const stepMs = 40;
    const increment = reducedMotion ? 4.5 : 1.35;

    const timer = window.setInterval(() => {
      setProgress((prev) => {
        const next = Math.min(100, prev + increment);
        if (next >= 100 && !completedRef.current) {
          completedRef.current = true;
          window.setTimeout(() => onComplete(), reducedMotion ? 200 : 480);
        }
        return next;
      });
    }, stepMs);

    return () => window.clearInterval(timer);
  }, [paused, reducedMotion, onComplete]);

  const currentStage =
    [...BOOT_STAGES].reverse().find((s) => progress >= s.threshold) ??
    BOOT_STAGES[0];

  return (
    <motion.div
      initial={{ opacity: 1 }}
      exit={
        reducedMotion
          ? { opacity: 0, transition: { duration: 0.2 } }
          : {
              opacity: 0,
              scale: 1.03,
              transition: { duration: 0.45, ease: [0.22, 1, 0.36, 1] },
            }
      }
      className="fixed inset-0 z-50 bg-[#05060b] text-zinc-100 overflow-hidden flex flex-col justify-between"
      role="dialog"
      aria-modal="true"
      aria-label="AnomalyGuard AI system initialization"
    >
      {/* Background Moving Aurora Glow + 3D Robotics Scene */}
      <div
        aria-hidden="true"
        className={`absolute inset-0 z-0 pointer-events-none overflow-hidden ${
          paused ? 'backdrop-paused' : ''
        }`}
      >
        <div
          className="animate-aurora-1 absolute -top-36 -left-24 w-[32rem] h-[32rem] rounded-full opacity-45 blur-[130px]"
          style={{
            background:
              'radial-gradient(circle, rgba(6, 182, 212, 0.45) 0%, transparent 70%)',
          }}
        />
        <div
          className="animate-aurora-2 absolute -bottom-36 -right-24 w-[34rem] h-[34rem] rounded-full opacity-40 blur-[130px]"
          style={{
            background:
              'radial-gradient(circle, rgba(139, 92, 246, 0.45) 0%, transparent 70%)',
          }}
        />
      </div>

      {/* Background 3D Robotics Scene */}
      <div className="absolute inset-0 z-0">
        <RoboticsScene
          progress={progress}
          paused={paused}
          reducedMotion={reducedMotion}
        />
      </div>

      {/* Subtle Vignette & Radial Glow */}
      <div
        className="absolute inset-0 z-10 pointer-events-none"
        style={{
          background:
            'radial-gradient(circle at center, transparent 28%, rgba(5, 6, 11, 0.85) 85%)',
        }}
      />

      {/* Corner Tactical Targeting Brackets */}
      <div className="absolute inset-4 sm:inset-6 pointer-events-none z-20">
        <div className="absolute top-0 left-0 w-7 h-7 border-t-2 border-l-2 border-cyan-400/50 rounded-tl-md" />
        <div className="absolute top-0 right-0 w-7 h-7 border-t-2 border-r-2 border-cyan-400/50 rounded-tr-md" />
        <div className="absolute bottom-0 left-0 w-7 h-7 border-b-2 border-l-2 border-cyan-400/50 rounded-bl-md" />
        <div className="absolute bottom-0 right-0 w-7 h-7 border-b-2 border-r-2 border-cyan-400/50 rounded-br-md" />
      </div>

      {/* Top HUD Bar */}
      <div className="relative z-30 flex items-center justify-between px-6 sm:px-10 pt-6 sm:pt-8">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-cyan-500/10 border border-cyan-400/30 flex items-center justify-center shadow-[0_0_20px_rgba(6,182,212,0.25)]">
            <Cpu className="w-4 h-4 text-cyan-400" />
          </div>
          <div>
            <p className="text-xs font-mono font-bold tracking-[0.22em] text-white">
              ANOMALYGUARD AI
            </p>
            <p className="text-[11px] font-mono text-cyan-400/90">
              SENTINEL-MK4 // OPTICAL DEFENSE MATRIX
            </p>
          </div>
        </div>

        {/* Accessible Motion Pause & Skip Controls */}
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => setPaused((p) => !p)}
            className="px-3 py-2 rounded-lg bg-zinc-900/80 hover:bg-zinc-800 border border-white/10 text-zinc-200 font-mono text-xs flex items-center gap-1.5 transition-colors"
          >
            {paused ? (
              <>
                <Play className="w-3.5 h-3.5 text-cyan-400" />
                <span>Resume</span>
              </>
            ) : (
              <>
                <Pause className="w-3.5 h-3.5 text-cyan-400" />
                <span>Pause</span>
              </>
            )}
          </button>

          <button
            type="button"
            onClick={onComplete}
            className="gloss-btn px-4 py-2 rounded-xl bg-gradient-to-r from-cyan-500/80 to-blue-600/80 hover:from-cyan-400 hover:to-blue-500 border border-cyan-300/40 text-white font-mono text-xs font-semibold flex items-center gap-1.5 transition-all"
          >
            <span>Enter Console</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Bottom Telemetry & Native Accessible Progress HUD */}
      <div className="relative z-30 px-6 sm:px-10 pb-8 sm:pb-10">
        <div className="max-w-2xl mx-auto gloss-panel rounded-2xl p-5 space-y-3">
          <div className="flex items-center justify-between gap-4 font-mono text-xs">
            <div className="flex items-center gap-2 text-cyan-300">
              <ShieldCheck className="w-4 h-4 text-cyan-400 shrink-0" />
              <span role="status" aria-live="polite">
                {paused ? 'INITIALIZATION PAUSED' : currentStage.label}
              </span>
            </div>
            <span className="text-white font-bold tabular-nums">
              {Math.round(progress)}%
            </span>
          </div>

          <progress
            className="robotics-progress w-full h-2.5 block"
            value={Math.round(progress)}
            max={100}
            aria-label="Sentinel system initialization progress"
          />

          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-zinc-400 pt-0.5">
            <span>ACTUATORS: 4x 6-DOF GIMBAL ARMS</span>
            <span>ENGINE: CONVLSTM-2D // 4-CLASS TELEMETRY</span>
          </div>
        </div>
      </div>
    </motion.div>
  );
}
