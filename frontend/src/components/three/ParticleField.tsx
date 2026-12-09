import { useEffect, useMemo, useRef, useState } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import * as THREE from 'three';

interface ParticleFieldProps {
  count?: number;
  paused?: boolean;
  reducedMotion?: boolean;
}

function FloatingParticles({
  count = 140,
  motionActive = true,
}: {
  count?: number;
  motionActive?: boolean;
}) {
  const cyanRef = useRef<THREE.Points>(null);
  const violetRef = useRef<THREE.Points>(null);

  const [cyanPositions, cyanSpeeds, violetPositions, violetSpeeds] = useMemo(() => {
    const half = Math.floor(count / 2);
    const cPos = new Float32Array(half * 3);
    const cSpd = new Float32Array(half);
    const vPos = new Float32Array(half * 3);
    const vSpd = new Float32Array(half);

    for (let i = 0; i < half; i++) {
      cPos[i * 3] = (Math.random() - 0.5) * 16;
      cPos[i * 3 + 1] = (Math.random() - 0.5) * 14;
      cPos[i * 3 + 2] = (Math.random() - 0.5) * 10;
      cSpd[i] = 0.08 + Math.random() * 0.14;

      vPos[i * 3] = (Math.random() - 0.5) * 16;
      vPos[i * 3 + 1] = (Math.random() - 0.5) * 14;
      vPos[i * 3 + 2] = (Math.random() - 0.5) * 10;
      vSpd[i] = 0.06 + Math.random() * 0.12;
    }
    return [cPos, cSpd, vPos, vSpd];
  }, [count]);

  useFrame((state, delta) => {
    if (!motionActive) return;

    const updateLayer = (
      ref: React.RefObject<THREE.Points | null>,
      speeds: Float32Array,
      rotSpeed: number
    ) => {
      if (!ref.current) return;
      const posAttr = ref.current.geometry.attributes
        .position as THREE.BufferAttribute;
      const array = posAttr.array as Float32Array;
      for (let i = 0; i < speeds.length; i++) {
        array[i * 3 + 1] += speeds[i] * delta * 0.75;
        if (array[i * 3 + 1] > 7) {
          array[i * 3 + 1] = -7;
        }
      }
      posAttr.needsUpdate = true;
      ref.current.rotation.y = state.clock.elapsedTime * rotSpeed;
      ref.current.rotation.x = THREE.MathUtils.lerp(
        ref.current.rotation.x,
        state.pointer.y * 0.08,
        0.04
      );
    };

    updateLayer(cyanRef, cyanSpeeds, 0.035);
    updateLayer(violetRef, violetSpeeds, -0.025);
  });

  return (
    <group>
      <points ref={cyanRef}>
        <bufferGeometry>
          <bufferAttribute
            attach="attributes-position"
            args={[cyanPositions, 3]}
          />
        </bufferGeometry>
        <pointsMaterial
          size={0.075}
          color="#38bdf8"
          transparent
          opacity={0.55}
          blending={THREE.AdditiveBlending}
          sizeAttenuation
        />
      </points>
      <points ref={violetRef}>
        <bufferGeometry>
          <bufferAttribute
            attach="attributes-position"
            args={[violetPositions, 3]}
          />
        </bufferGeometry>
        <pointsMaterial
          size={0.065}
          color="#a78bfa"
          transparent
          opacity={0.45}
          blending={THREE.AdditiveBlending}
          sizeAttenuation
        />
      </points>
    </group>
  );
}

export default function ParticleField({
  count = 140,
  paused = false,
  reducedMotion = false,
}: ParticleFieldProps) {
  const [hasWebGl, setHasWebGl] = useState(true);

  useEffect(() => {
    try {
      const canvas = document.createElement('canvas');
      const gl =
        canvas.getContext('webgl') || canvas.getContext('experimental-webgl');
      if (!gl) setHasWebGl(false);
    } catch {
      setHasWebGl(false);
    }
  }, []);

  if (!hasWebGl) {
    return null;
  }

  return (
    <div className="absolute inset-0 pointer-events-none z-0">
      <Canvas
        camera={{ position: [0, 0, 8], fov: 60 }}
        gl={{ alpha: true, antialias: false, powerPreference: 'low-power' }}
        dpr={[1, 1.5]}
      >
        <FloatingParticles
          count={count}
          motionActive={!paused && !reducedMotion}
        />
      </Canvas>
    </div>
  );
}
