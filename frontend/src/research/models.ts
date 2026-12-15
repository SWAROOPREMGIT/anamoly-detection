import { Box, CircuitBoard, Film, Layers3, ScanLine, SlidersHorizontal, Waypoints } from 'lucide-react';
import type { ModelId } from './artifacts';

export const models: { value: ModelId; label: string }[] = [
  { value: 'r3d-18', label: 'R3D-18' }, { value: 'convlstm', label: 'ConvLSTM' }, { value: 'two-stream', label: 'Two-stream' },
];

export const r3dStages = [
  { title: 'Video clip', detail: 'RGB frames', icon: Film },
  { title: 'Preprocess', detail: '16 × 112 × 112', icon: SlidersHorizontal },
  { title: '3D convolution', detail: 'Space and time', icon: ScanLine },
  { title: 'Residual stages', detail: 'Four stages', icon: Layers3 },
  { title: 'Global pooling', detail: '512 features', icon: Box },
  { title: 'Classifier', detail: 'Dropout + linear', icon: CircuitBoard },
  { title: 'Probabilities', detail: 'NonFight / Fight', icon: Waypoints },
];
