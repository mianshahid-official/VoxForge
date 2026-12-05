import React from 'react';

export const Vignette: React.FC = () => {
  return (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        zIndex: 90,
        pointerEvents: 'none',
        background: 'radial-gradient(circle, transparent 48%, rgba(0,0,0,0.74) 100%)',
      }}
    />
  );
};
