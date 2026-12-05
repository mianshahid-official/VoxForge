import React from 'react';
import { COLORS } from '../tokens';

interface RippleRingsProps {
  ripplesAt?: number[];
  localT: number;
  cx?: number;
  cy?: number;
  color?: string;
}

export const RippleRings: React.FC<RippleRingsProps> = ({
  ripplesAt,
  localT,
  cx = 540,
  cy = 960,
  color = COLORS.hudCyan,
}) => {
  if (!ripplesAt || ripplesAt.length === 0) return null;

  return (
    <g pointerEvents="none">
      {ripplesAt.map((triggerTime, idx) => {
        const dt = localT - triggerTime;
        if (dt < 0 || dt > 1.8) return null;
        return [0, 0.22, 0.44].map((stagger, ringIdx) => {
          const rdt = dt - stagger;
          if (rdt < 0 || rdt > 1.2) return null;
          const p = rdt / 1.2;
          const r = 280 + p * 300;
          const opacity = 0.8 * (1 - p);
          return (
            <circle
              key={`${idx}-${ringIdx}`}
              cx={cx}
              cy={cy}
              r={r}
              fill="none"
              stroke={color}
              strokeWidth={4 - p * 2}
              opacity={opacity}
            />
          );
        });
      })}
    </g>
  );
};
