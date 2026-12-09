import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import Sidebar from './Sidebar';
import Header from './Header';
import AmbientGlossBackdrop from '../three/AmbientGlossBackdrop';

interface LayoutProps {
  children: ReactNode;
  onReplayBoot?: () => void;
}

export default function Layout({ children, onReplayBoot }: LayoutProps) {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [motionPaused, setMotionPaused] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    setReducedMotion(mq.matches);
    const onChange = (e: MediaQueryListEvent) => setReducedMotion(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  return (
    <div className="min-h-screen bg-[#04060d] text-zinc-200 relative selection:bg-cyan-500/30 selection:text-white">
      {/* Moving Animated Liquid-Aurora + 3D Particle Backdrop */}
      <AmbientGlossBackdrop
        paused={motionPaused}
        reducedMotion={reducedMotion}
      />

      {/* Main Structural Components */}
      <Sidebar
        collapsed={sidebarCollapsed}
        onToggle={() => setSidebarCollapsed(!sidebarCollapsed)}
      />

      <Header
        sidebarCollapsed={sidebarCollapsed}
        onReplayBoot={onReplayBoot}
        motionPaused={motionPaused}
        onToggleMotion={() => setMotionPaused((prev) => !prev)}
      />

      {/* Dynamic Content Area */}
      <main
        className={`relative z-10 pt-16 min-h-screen transition-all duration-300 flex flex-col ${
          sidebarCollapsed ? 'pl-20' : 'pl-64'
        }`}
      >
        <div className="flex-1 p-6 md:p-8 max-w-7xl mx-auto w-full">
          {children}
        </div>

        {/* Global Footer */}
        <footer className="gloss-bar border-t border-white/[0.08] py-4 px-8 text-center text-xs font-mono text-zinc-400 flex flex-col sm:flex-row items-center justify-between gap-2">
          <span>
            ANOMALY DETECTION & VIOLENCE RECOGNITION // POWERED BY CONVLSTM
          </span>
          <span className="flex items-center gap-2">
            <span className="w-1.5 h-1.5 rounded-full bg-cyan-400 shadow-[0_0_8px_rgba(6,182,212,0.9)]" />
            STATION ID: SEC-TERMINAL-01
          </span>
        </footer>
      </main>
    </div>
  );
}
