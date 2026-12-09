import { useEffect, useMemo, useRef, useState } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import * as THREE from 'three';

interface RoboticsSceneProps {
  progress: number;
  paused: boolean;
  reducedMotion: boolean;
}

interface RoboticArmProps {
  angle: number;
  armIndex: number;
  progress: number;
  motionActive: boolean;
}

function RoboticArmAssembly({
  angle,
  armIndex,
  progress,
  motionActive,
}: RoboticArmProps) {
  const shoulderRef = useRef<THREE.Group>(null);
  const elbowRef = useRef<THREE.Group>(null);
  const wristRef = useRef<THREE.Group>(null);

  const normalizedProgress = Math.min(1, Math.max(0, progress / 100));

  useFrame((state) => {
    const t = state.clock.elapsedTime;
    const phase = armIndex * (Math.PI / 2);

    if (shoulderRef.current) {
      // Unfold from stowed angle (0.95 rad) to calibrated active angle (-0.15 rad)
      const targetShoulder =
        THREE.MathUtils.lerp(0.95, -0.15, normalizedProgress) +
        (motionActive ? Math.sin(t * 1.4 + phase) * 0.06 : 0);
      shoulderRef.current.rotation.z = THREE.MathUtils.lerp(
        shoulderRef.current.rotation.z,
        targetShoulder,
        0.08
      );
    }

    if (elbowRef.current) {
      const targetElbow =
        THREE.MathUtils.lerp(-1.35, -0.45, normalizedProgress) +
        (motionActive ? Math.cos(t * 1.8 + phase) * 0.08 : 0);
      elbowRef.current.rotation.z = THREE.MathUtils.lerp(
        elbowRef.current.rotation.z,
        targetElbow,
        0.08
      );
    }

    if (wristRef.current && motionActive) {
      wristRef.current.rotation.y = t * 1.6 + phase;
    }
  });

  return (
    <group rotation={[0, angle, 0]}>
      {/* Shoulder Mount */}
      <group position={[1.75, 0, 0]} ref={shoulderRef}>
        <mesh rotation={[Math.PI / 2, 0, 0]}>
          <cylinderGeometry args={[0.16, 0.18, 0.28, 16]} />
          <meshStandardMaterial
            color="#1e293b"
            metalness={0.9}
            roughness={0.25}
          />
        </mesh>
        {/* Cyan Servo Ring */}
        <mesh rotation={[Math.PI / 2, 0, 0]} position={[0, 0, 0.15]}>
          <torusGeometry args={[0.13, 0.02, 8, 24]} />
          <meshStandardMaterial
            color="#06b6d4"
            emissive="#06b6d4"
            emissiveIntensity={1.6}
          />
        </mesh>

        {/* Upper Arm Strut */}
        <mesh position={[0.48, 0, 0]}>
          <boxGeometry args={[0.92, 0.14, 0.16]} />
          <meshStandardMaterial
            color="#334155"
            metalness={0.85}
            roughness={0.3}
          />
        </mesh>
        <mesh position={[0.48, 0.08, 0]}>
          <boxGeometry args={[0.72, 0.03, 0.06]} />
          <meshStandardMaterial
            color="#38bdf8"
            emissive="#0284c7"
            emissiveIntensity={0.9}
          />
        </mesh>

        {/* Elbow Actuator */}
        <group position={[0.96, 0, 0]} ref={elbowRef}>
          <mesh rotation={[Math.PI / 2, 0, 0]}>
            <cylinderGeometry args={[0.12, 0.12, 0.24, 16]} />
            <meshStandardMaterial
              color="#0f172a"
              metalness={0.9}
              roughness={0.2}
            />
          </mesh>
          <mesh rotation={[Math.PI / 2, 0, 0]} position={[0, 0, 0.13]}>
            <torusGeometry args={[0.09, 0.016, 8, 20]} />
            <meshStandardMaterial
              color="#8b5cf6"
              emissive="#8b5cf6"
              emissiveIntensity={1.4}
            />
          </mesh>

          {/* Forearm */}
          <mesh position={[0.4, 0, 0]}>
            <boxGeometry args={[0.78, 0.1, 0.12]} />
            <meshStandardMaterial
              color="#475569"
              metalness={0.85}
              roughness={0.25}
            />
          </mesh>

          {/* Optical Laser Gripper / Emitter Tip */}
          <group position={[0.84, 0, 0]} ref={wristRef}>
            <mesh rotation={[0, 0, -Math.PI / 2]}>
              <coneGeometry args={[0.11, 0.26, 6]} />
              <meshStandardMaterial
                color="#0f172a"
                metalness={0.95}
                roughness={0.2}
              />
            </mesh>
            <mesh position={[0.14, 0, 0]}>
              <sphereGeometry args={[0.055, 12, 12]} />
              <meshStandardMaterial
                color="#22d3ee"
                emissive="#22d3ee"
                emissiveIntensity={2.2}
              />
            </mesh>
          </group>
        </group>
      </group>
    </group>
  );
}

function SentinelRig({
  progress,
  motionActive,
}: {
  progress: number;
  motionActive: boolean;
}) {
  const rootRef = useRef<THREE.Group>(null);
  const outerRingRef = useRef<THREE.Group>(null);
  const middleGimbalRef = useRef<THREE.Group>(null);
  const innerGimbalRef = useRef<THREE.Group>(null);
  const eyeRef = useRef<THREE.Group>(null);
  const scanBeamRef = useRef<THREE.Mesh>(null);

  const clampAngles = useMemo(
    () => Array.from({ length: 12 }, (_, i) => (i / 12) * Math.PI * 2),
    []
  );

  const armAngles = useMemo(
    () => [0, Math.PI / 2, Math.PI, (3 * Math.PI) / 2],
    []
  );

  useFrame((state, delta) => {
    const t = state.clock.elapsedTime;

    if (rootRef.current) {
      const targetRotX = motionActive ? state.pointer.y * 0.22 : 0;
      const targetRotY = motionActive
        ? state.pointer.x * 0.35 + Math.sin(t * 0.35) * 0.15
        : 0.25;
      rootRef.current.rotation.x = THREE.MathUtils.lerp(
        rootRef.current.rotation.x,
        targetRotX,
        0.05
      );
      rootRef.current.rotation.y = THREE.MathUtils.lerp(
        rootRef.current.rotation.y,
        targetRotY,
        0.05
      );
      rootRef.current.position.y = motionActive
        ? Math.sin(t * 1.1) * 0.1
        : 0;
    }

    if (!motionActive) return;

    if (outerRingRef.current) {
      outerRingRef.current.rotation.z += delta * 0.28;
    }
    if (middleGimbalRef.current) {
      middleGimbalRef.current.rotation.x += delta * 0.65;
      middleGimbalRef.current.rotation.y -= delta * 0.4;
    }
    if (innerGimbalRef.current) {
      innerGimbalRef.current.rotation.y += delta * 0.95;
      innerGimbalRef.current.rotation.z -= delta * 0.55;
    }
    if (eyeRef.current) {
      eyeRef.current.rotation.y = Math.sin(t * 1.2) * 0.45;
      eyeRef.current.rotation.x = Math.cos(t * 0.9) * 0.2;
    }
    if (scanBeamRef.current) {
      scanBeamRef.current.rotation.z = Math.sin(t * 1.8) * 0.35;
    }
  });

  return (
    <group ref={rootRef}>
      {/* Outer Armored Chassis Ring + 12 Machined Servo Clamps */}
      <group ref={outerRingRef}>
        <mesh>
          <torusGeometry args={[1.75, 0.085, 16, 64]} />
          <meshStandardMaterial
            color="#1e293b"
            metalness={0.92}
            roughness={0.22}
          />
        </mesh>
        <mesh>
          <torusGeometry args={[1.64, 0.02, 12, 64]} />
          <meshStandardMaterial
            color="#06b6d4"
            emissive="#06b6d4"
            emissiveIntensity={1.2}
          />
        </mesh>

        {clampAngles.map((a, idx) => (
          <group key={idx} rotation={[0, 0, a]}>
            <mesh position={[1.76, 0, 0]}>
              <boxGeometry args={[0.2, 0.12, 0.24]} />
              <meshStandardMaterial
                color="#334155"
                metalness={0.9}
                roughness={0.25}
              />
            </mesh>
            {idx % 3 === 0 && (
              <mesh position={[1.88, 0, 0]}>
                <boxGeometry args={[0.04, 0.06, 0.12]} />
                <meshStandardMaterial
                  color="#38bdf8"
                  emissive="#38bdf8"
                  emissiveIntensity={1.6}
                />
              </mesh>
            )}
          </group>
        ))}
      </group>

      {/* 4 Articulated 6-DOF Robotic Scanner Arms */}
      {armAngles.map((angle, idx) => (
        <RoboticArmAssembly
          key={idx}
          angle={angle}
          armIndex={idx}
          progress={progress}
          motionActive={motionActive}
        />
      ))}

      {/* Middle Gyroscopic Gimbal Ring */}
      <group ref={middleGimbalRef}>
        <mesh>
          <torusGeometry args={[1.32, 0.045, 16, 56]} />
          <meshStandardMaterial
            color="#0f172a"
            metalness={0.9}
            roughness={0.2}
          />
        </mesh>
        <mesh>
          <torusGeometry args={[1.32, 0.018, 12, 56]} />
          <meshStandardMaterial
            color="#3b82f6"
            emissive="#3b82f6"
            emissiveIntensity={1.4}
          />
        </mesh>
        {[0, Math.PI / 2, Math.PI, (3 * Math.PI) / 2].map((a, i) => (
          <mesh
            key={i}
            position={[Math.cos(a) * 1.32, Math.sin(a) * 1.32, 0]}
          >
            <sphereGeometry args={[0.075, 12, 12]} />
            <meshStandardMaterial
              color="#22d3ee"
              emissive="#22d3ee"
              emissiveIntensity={1.8}
            />
          </mesh>
        ))}
      </group>

      {/* Inner High-Speed Stabilizer Ring */}
      <group ref={innerGimbalRef}>
        <mesh>
          <torusGeometry args={[0.98, 0.032, 16, 48]} />
          <meshStandardMaterial
            color="#8b5cf6"
            emissive="#7c3aed"
            emissiveIntensity={1.3}
            metalness={0.85}
            roughness={0.2}
          />
        </mesh>
      </group>

      {/* Central Robotic Optical Lidar Eye */}
      <group ref={eyeRef}>
        {/* Armored Outer Shell */}
        <mesh>
          <sphereGeometry args={[0.64, 32, 32]} />
          <meshStandardMaterial
            color="#0f172a"
            metalness={0.95}
            roughness={0.18}
          />
        </mesh>
        {/* Wireframe Geodesic Cage */}
        <mesh>
          <icosahedronGeometry args={[0.7, 1]} />
          <meshBasicMaterial
            color="#38bdf8"
            wireframe
            transparent
            opacity={0.22}
          />
        </mesh>
        {/* Optical Iris Ring */}
        <mesh position={[0, 0, 0.56]}>
          <torusGeometry args={[0.28, 0.04, 16, 36]} />
          <meshStandardMaterial
            color="#06b6d4"
            emissive="#06b6d4"
            emissiveIntensity={2.0}
          />
        </mesh>
        {/* Glowing Photonic Core Lens */}
        <mesh position={[0, 0, 0.54]}>
          <sphereGeometry args={[0.21, 24, 24]} />
          <meshStandardMaterial
            color="#22d3ee"
            emissive="#06b6d4"
            emissiveIntensity={2.6}
            roughness={0.1}
          />
        </mesh>

        {/* Volumetric Lidar Scan Cone */}
        <mesh
          ref={scanBeamRef}
          position={[0, 0, 1.85]}
          rotation={[Math.PI / 2, 0, 0]}
        >
          <coneGeometry args={[1.05, 2.5, 32, 1, true]} />
          <meshBasicMaterial
            color="#06b6d4"
            transparent
            opacity={0.11}
            side={THREE.DoubleSide}
            blending={THREE.AdditiveBlending}
            depthWrite={false}
          />
        </mesh>
      </group>
    </group>
  );
}

function TelemetryFloor({ motionActive }: { motionActive: boolean }) {
  const ringRef = useRef<THREE.Mesh>(null);
  const particlesRef = useRef<THREE.Points>(null);

  const particlePositions = useMemo(() => {
    const count = 160;
    const arr = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const r = 2.6 + ((i * 37) % 100) / 35;
      const theta = i * 0.6180339887 * Math.PI * 2;
      arr[i * 3] = Math.cos(theta) * r;
      arr[i * 3 + 1] = (((i * 19) % 100) / 100 - 0.5) * 4.5;
      arr[i * 3 + 2] = Math.sin(theta) * r;
    }
    return arr;
  }, []);

  useFrame((_, delta) => {
    if (!motionActive) return;
    if (ringRef.current) {
      ringRef.current.rotation.z += delta * 0.25;
    }
    if (particlesRef.current) {
      particlesRef.current.rotation.y += delta * 0.08;
    }
  });

  return (
    <group>
      <gridHelper
        args={[16, 24, '#0ea5e9', '#1e293b']}
        position={[0, -2.4, 0]}
      />
      <mesh
        ref={ringRef}
        position={[0, -2.38, 0]}
        rotation={[-Math.PI / 2, 0, 0]}
      >
        <ringGeometry args={[2.1, 2.22, 64]} />
        <meshBasicMaterial
          color="#06b6d4"
          transparent
          opacity={0.45}
          side={THREE.DoubleSide}
        />
      </mesh>
      <points ref={particlesRef}>
        <bufferGeometry>
          <bufferAttribute
            attach="attributes-position"
            args={[particlePositions, 3]}
          />
        </bufferGeometry>
        <pointsMaterial
          size={0.055}
          color="#38bdf8"
          transparent
          opacity={0.65}
          blending={THREE.AdditiveBlending}
          sizeAttenuation
        />
      </points>
    </group>
  );
}

function RoboticsFallback({ progress }: { progress: number }) {
  return (
    <div className="w-full h-full flex items-center justify-center relative">
      <div className="relative w-64 h-64 flex items-center justify-center">
        <div className="absolute inset-0 rounded-full border-2 border-cyan-500/30 border-t-cyan-400 animate-spin [animation-duration:6s]" />
        <div className="absolute inset-5 rounded-full border-2 border-purple-500/30 border-b-purple-400 animate-spin [animation-duration:4s] [animation-direction:reverse]" />
        <div className="w-28 h-28 rounded-full bg-cyan-500/10 border border-cyan-400/50 shadow-[0_0_40px_rgba(6,182,212,0.35)] flex items-center justify-center">
          <span className="font-mono text-lg font-bold text-cyan-300">
            {Math.round(progress)}%
          </span>
        </div>
      </div>
    </div>
  );
}

export default function RoboticsScene({
  progress,
  paused,
  reducedMotion,
}: RoboticsSceneProps) {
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
    return <RoboticsFallback progress={progress} />;
  }

  const motionActive = !paused && !reducedMotion;

  return (
    <div className="w-full h-full relative">
      <Canvas
        camera={{ position: [0, 0.35, 6.4], fov: 46 }}
        gl={{ alpha: true, antialias: true }}
        dpr={[1, 2]}
      >
        <ambientLight intensity={0.45} />
        <directionalLight position={[5, 6, 5]} intensity={1.4} color="#e0f2fe" />
        <pointLight position={[-4, 2, 3]} intensity={2.2} color="#06b6d4" />
        <pointLight position={[4, -2, 2]} intensity={1.8} color="#8b5cf6" />
        <pointLight position={[0, 3, -3]} intensity={1.4} color="#3b82f6" />

        <SentinelRig progress={progress} motionActive={motionActive} />
        <TelemetryFloor motionActive={motionActive} />
      </Canvas>
    </div>
  );
}
