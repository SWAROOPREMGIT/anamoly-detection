import { useRef, useMemo, useState, useEffect } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import * as THREE from 'three';

// Inner 3D Neural Nodes and Synaptic Connections + Robotic Gimbal Rings
function NeuralGraph() {
  const groupRef = useRef<THREE.Group>(null);
  const outerGimbalRef = useRef<THREE.Group>(null);
  const innerGimbalRef = useRef<THREE.Group>(null);
  const nodesCount = 38;

  // Generate deterministic 3D node positions & connection indices
  const { positions, connections } = useMemo(() => {
    const coords: [number, number, number][] = [];
    // Distribute in a spherical cloud with organic clusters
    for (let i = 0; i < nodesCount; i++) {
      const phi = Math.acos(-1 + (2 * i) / nodesCount);
      const theta = Math.sqrt(nodesCount * Math.PI) * phi;
      const radius = 2.1 + Math.sin(i * 1.5) * 0.45;
      coords.push([
        radius * Math.cos(theta) * Math.sin(phi),
        radius * Math.sin(theta) * Math.sin(phi),
        radius * Math.cos(phi),
      ]);
    }

    const conns: number[] = [];
    // Connect nodes within a proximity threshold
    for (let i = 0; i < nodesCount; i++) {
      for (let j = i + 1; j < nodesCount; j++) {
        const dx = coords[i][0] - coords[j][0];
        const dy = coords[i][1] - coords[j][1];
        const dz = coords[i][2] - coords[j][2];
        const dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (dist < 1.55) {
          conns.push(...coords[i], ...coords[j]);
        }
      }
    }

    return {
      positions: new Float32Array(coords.flat()),
      connections: new Float32Array(conns),
    };
  }, []);

  // Continuous subtle rotation & interactive mouse parallax
  useFrame((state, delta) => {
    if (groupRef.current) {
      const targetRotX =
        state.pointer.y * 0.4 + Math.sin(state.clock.elapsedTime * 0.3) * 0.12;
      const targetRotY =
        state.pointer.x * 0.6 + state.clock.elapsedTime * 0.18;
      groupRef.current.rotation.x = THREE.MathUtils.lerp(
        groupRef.current.rotation.x,
        targetRotX,
        0.05
      );
      groupRef.current.rotation.y = THREE.MathUtils.lerp(
        groupRef.current.rotation.y,
        targetRotY,
        0.05
      );
    }
    if (outerGimbalRef.current) {
      outerGimbalRef.current.rotation.z += delta * 0.35;
      outerGimbalRef.current.rotation.x += delta * 0.2;
    }
    if (innerGimbalRef.current) {
      innerGimbalRef.current.rotation.y -= delta * 0.55;
      innerGimbalRef.current.rotation.z -= delta * 0.25;
    }
  });

  return (
    <group ref={groupRef}>
      {/* Synaptic connection lines */}
      <lineSegments>
        <bufferGeometry>
          <bufferAttribute
            attach="attributes-position"
            args={[connections, 3]}
          />
        </bufferGeometry>
        <lineBasicMaterial
          color="#06b6d4"
          transparent
          opacity={0.35}
          blending={THREE.AdditiveBlending}
        />
      </lineSegments>

      {/* Primary Neural Nodes */}
      <points>
        <bufferGeometry>
          <bufferAttribute
            attach="attributes-position"
            args={[positions, 3]}
          />
        </bufferGeometry>
        <pointsMaterial
          size={0.16}
          color="#38bdf8"
          transparent
          opacity={0.85}
          blending={THREE.AdditiveBlending}
          sizeAttenuation
        />
      </points>

      {/* Outer Robotic Gyro Ring */}
      <group ref={outerGimbalRef}>
        <mesh>
          <torusGeometry args={[2.55, 0.035, 12, 64]} />
          <meshStandardMaterial
            color="#1e293b"
            metalness={0.9}
            roughness={0.25}
          />
        </mesh>
        {[0, Math.PI / 2, Math.PI, (3 * Math.PI) / 2].map((a, idx) => (
          <mesh
            key={idx}
            position={[Math.cos(a) * 2.55, Math.sin(a) * 2.55, 0]}
          >
            <boxGeometry args={[0.14, 0.14, 0.14]} />
            <meshStandardMaterial
              color="#06b6d4"
              emissive="#06b6d4"
              emissiveIntensity={1.5}
            />
          </mesh>
        ))}
      </group>

      {/* Inner Stabilizer Ring */}
      <group ref={innerGimbalRef}>
        <mesh>
          <torusGeometry args={[1.35, 0.025, 12, 48]} />
          <meshStandardMaterial
            color="#8b5cf6"
            emissive="#7c3aed"
            emissiveIntensity={1.2}
          />
        </mesh>
      </group>

      {/* Center glowing robotic core */}
      <mesh>
        <icosahedronGeometry args={[0.55, 1]} />
        <meshBasicMaterial
          color="#8b5cf6"
          transparent
          opacity={0.25}
          wireframe
        />
      </mesh>
      <mesh>
        <sphereGeometry args={[0.25, 20, 20]} />
        <meshStandardMaterial
          color="#22d3ee"
          emissive="#06b6d4"
          emissiveIntensity={2.0}
        />
      </mesh>
    </group>
  );
}

// Fallback CSS/SVG animation in case WebGL is disabled or encounters issue
function NeuralFallback() {
  return (
    <div className="w-full h-full flex items-center justify-center relative overflow-hidden">
      <div className="w-48 h-48 rounded-full border border-cyan-500/20 animate-spin [animation-duration:15s] flex items-center justify-center">
        <div className="w-36 h-36 rounded-full border border-purple-500/30 animate-spin [animation-duration:10s] [animation-direction:reverse] flex items-center justify-center">
          <div className="w-20 h-20 rounded-full bg-cyan-500/10 border border-cyan-400/40 shadow-[0_0_30px_rgba(6,182,212,0.4)] flex items-center justify-center">
            <span className="w-4 h-4 rounded-full bg-cyan-400 animate-pulse" />
          </div>
        </div>
      </div>
    </div>
  );
}

export default function NeuralNetwork() {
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
    return <NeuralFallback />;
  }

  return (
    <div className="w-full h-full min-h-[280px] relative pointer-events-none">
      <Canvas
        camera={{ position: [0, 0, 5.2], fov: 45 }}
        gl={{ alpha: true, antialias: true }}
      >
        <ambientLight intensity={0.5} />
        <directionalLight position={[4, 5, 4]} intensity={1.2} color="#e0f2fe" />
        <pointLight position={[-4, -2, 3]} intensity={1.5} color="#06b6d4" />
        <NeuralGraph />
      </Canvas>
    </div>
  );
}
