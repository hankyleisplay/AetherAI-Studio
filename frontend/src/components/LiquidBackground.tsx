import React from 'react';
import { AgentState } from '../types';

interface LiquidBackgroundProps {
  state: AgentState;
}

/**
 * Obsidian Studio renders a clean, distraction-free matte canvas (#111113 / #070709)
 * without animated aurora blobs or floating particles. Kept as a no-op export for API stability.
 */
export const LiquidBackground: React.FC<LiquidBackgroundProps> = () => {
  return null;
};
