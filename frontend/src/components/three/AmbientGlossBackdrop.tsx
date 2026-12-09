import ParticleField from './ParticleField';

interface AmbientGlossBackdropProps {
  paused: boolean;
  reducedMotion: boolean;
}

export default function AmbientGlossBackdrop({
  paused,
  reducedMotion,
}: AmbientGlossBackdropProps) {
  return (
    <div
      aria-hidden="true"
      className={`fixed inset-0 pointer-events-none z-0 overflow-hidden bg-[#04060d] ${
        paused ? 'backdrop-paused' : ''
      }`}
    >
      {/* Base Liquid Gradient Canvas */}
      <div
        className="absolute inset-0"
        style={{
          background:
            'radial-gradient(circle at 20% 20%, rgba(14, 116, 144, 0.22), transparent 48%), radial-gradient(circle at 80% 78%, rgba(109, 40, 217, 0.2), transparent 52%), linear-gradient(160deg, #050814 0%, #070912 50%, #03040a 100%)',
        }}
      />

      {/* Drifting Liquid Aurora Orbs (GPU-composited transform animations) */}
      <div
        className="animate-aurora-1 absolute -top-44 -left-32 w-[36rem] h-[36rem] rounded-full opacity-55 blur-[130px]"
        style={{
          background:
            'radial-gradient(circle, rgba(6, 182, 212, 0.42) 0%, rgba(37, 99, 235, 0.16) 55%, transparent 75%)',
        }}
      />

      <div
        className="animate-aurora-2 absolute -bottom-44 -right-28 w-[38rem] h-[38rem] rounded-full opacity-50 blur-[140px]"
        style={{
          background:
            'radial-gradient(circle, rgba(139, 92, 246, 0.4) 0%, rgba(14, 165, 233, 0.14) 55%, transparent 75%)',
        }}
      />

      <div
        className="animate-aurora-3 absolute top-1/2 left-1/2 w-[42rem] h-[28rem] rounded-full opacity-35 blur-[150px]"
        style={{
          background:
            'radial-gradient(ellipse, rgba(56, 189, 248, 0.3) 0%, rgba(99, 102, 241, 0.18) 50%, transparent 75%)',
        }}
      />

      {/* Slowly Drifting Cyber Grid */}
      <div
        className="animate-grid-drift absolute -inset-12 opacity-[0.045]"
        style={{
          backgroundImage:
            'linear-gradient(to right, rgba(148, 163, 184, 0.5) 1px, transparent 1px), linear-gradient(to bottom, rgba(148, 163, 184, 0.5) 1px, transparent 1px)',
          backgroundSize: '44px 44px',
        }}
      />

      {/* Ambient Gloss Light Sweep */}
      <div
        className="animate-sheen-sweep absolute inset-y-0 left-0 w-1/3 opacity-[0.06]"
        style={{
          background:
            'linear-gradient(90deg, transparent, rgba(186, 230, 253, 0.7), transparent)',
        }}
      />

      {/* 3D Interactive Floating Telemetry Particles */}
      <ParticleField
        count={140}
        paused={paused}
        reducedMotion={reducedMotion}
      />
    </div>
  );
}
