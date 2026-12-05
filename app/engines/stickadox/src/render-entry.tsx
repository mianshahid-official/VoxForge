import React from 'react';
import { createRoot } from 'react-dom/client';
import { flushSync } from 'react-dom';
import { Composition } from './engine/Composition';
import type { EpisodeSpec } from './engine/types';

declare global {
  interface Window {
    __hf?: {
      duration: number;
      seek: (t: number) => void;
    };
    __SET_EPISODE__?: (ep: EpisodeSpec) => void;
  }
}

let activeEpisode: EpisodeSpec = {
  meta: {
    id: 'default',
    title: 'Stickadox Scene',
    width: 1280,
    height: 720,
    fps: 24,
    duration: 4.0,
  },
  audio: { voiceoverPath: '', musicVolume: 0, sfxEvents: [] },
  scenes: [
    {
      id: '001',
      start: 0,
      end: 4.0,
      template: 'WideEstablishing',
      environment: 'blueprint_grid',
      particleMode: 'dust',
    },
  ],
};

const rootEl = document.getElementById('root');
if (rootEl) {
  const root = createRoot(rootEl);

  const syncStageSize = (ep: EpisodeSpec) => {
    const w = ep.meta.width || 1280;
    const h = ep.meta.height || 720;
    document.documentElement.style.width = `${w}px`;
    document.documentElement.style.height = `${h}px`;
    document.body.style.width = `${w}px`;
    document.body.style.height = `${h}px`;
    rootEl.style.width = `${w}px`;
    rootEl.style.height = `${h}px`;
  };

  const renderAt = (t: number) => {
    flushSync(() => {
      root.render(
        <React.StrictMode>
          <Composition episode={activeEpisode} currentTime={t} />
        </React.StrictMode>
      );
    });
  };

  window.__SET_EPISODE__ = (ep: EpisodeSpec) => {
    activeEpisode = ep;
    syncStageSize(ep);
    if (window.__hf) {
      window.__hf.duration = ep.meta.duration;
    }
    renderAt(0);
  };

  window.__hf = {
    duration: activeEpisode.meta.duration,
    seek: (t: number) => renderAt(t),
  };

  syncStageSize(activeEpisode);
  renderAt(0);
}
