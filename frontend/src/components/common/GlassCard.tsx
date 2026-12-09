import { motion } from 'framer-motion';
import type { ReactNode } from 'react';

interface GlassCardProps {
  children: ReactNode;
  className?: string;
  hover?: boolean;
  glow?: 'blue' | 'cyan' | 'green' | 'red' | 'amber' | 'purple';
  onClick?: () => void;
}

const glowMap = {
  blue: 'shadow-glow-blue',
  cyan: 'shadow-glow-cyan',
  green: 'shadow-glow-green',
  red: 'shadow-glow-red',
  amber: 'shadow-glow-amber',
  purple: 'shadow-glow-purple',
};

export default function GlassCard({ children, className = '', hover = false, glow, onClick }: GlassCardProps) {
  return (
    <motion.div
      className={`
        gloss-card rounded-2xl transition-all duration-300
        ${glow ? glowMap[glow] : ''}
        ${hover ? 'cursor-pointer hover:border-white/25 hover:shadow-[0_20px_48px_-12px_rgba(6,182,212,0.22)]' : ''}
        ${className}
      `}
      whileHover={hover ? { y: -3, scale: 1.008 } : undefined}
      whileTap={hover ? { scale: 0.992 } : undefined}
      transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
      onClick={onClick}
    >
      <div className="relative z-10">{children}</div>
    </motion.div>
  );
}
