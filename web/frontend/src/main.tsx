import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router';
import { App } from './app/App';
import './styles.css';
import './styles/wireframe.css';

// three.js ColladaLoader 가 .dae 의 Z-UP 자산을 만났을 때 띄우는 informational 경고를 무음 처리.
// 노멀이 회전되지 않는다는 알림인데, 우리 씬(ambient + directional 조명)에선 시각 차이가 없고
// 7개 메쉬마다 매번 떠서 콘솔이 시끄러워지므로 메시지 텍스트로만 필터링.
const _origWarn = console.warn;
console.warn = (...args: unknown[]) => {
  if (typeof args[0] === 'string' && args[0].includes('Z-UP coordinate system')) return;
  _origWarn.apply(console, args);
};

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
