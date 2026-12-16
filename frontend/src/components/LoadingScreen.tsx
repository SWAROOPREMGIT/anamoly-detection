import { useEffect, useState } from 'react';

function useProgress(duration: number): number {
  const [value, setValue] = useState(0);
  useEffect(() => {
    let frame = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / duration);
      setValue(Math.round((1 - Math.pow(1 - t, 3)) * 100));
      if (t < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [duration]);
  return value;
}

export function LoadingScreen({ label = 'Loading workspace', full = false, duration = 1900 }: {
  label?: string; full?: boolean; duration?: number;
}) {
  const percent = useProgress(duration);
  return <div className={'loading-screen' + (full ? ' loading-screen-full' : '')}
    role="status" aria-label={label}>
    <div className="loading-scene" aria-hidden>
      <div className="loading-grid" />
      <div className="loading-rings"><span /><span /><span /><span /></div>
      <div className="loading-core">
        <span /><span /><span /><span /><span /><span />
      </div>
      <div className="loading-particles">
        {Array.from({ length: 10 }, (_, index) => <i key={index} />)}
      </div>
      <div className="loading-scan" />
    </div>
    <div className="loading-readout">
      <p className="loading-label mono">{label}</p>
      <div className="loading-percent mono" aria-hidden>
        {String(percent).padStart(3, '0')}<span>%</span>
      </div>
      <div className="loading-track" aria-hidden>
        <span style={{ width: percent + '%' }} />
      </div>
      <p className="loading-meta mono">Two-stream · RGB + Flow · Live ready</p>
    </div>
  </div>;
}
