import { useRef } from 'react';

// React Bits SpotlightCard pattern, adapted locally for Vanessa's renderer.
export default function SpotlightCard({ children, className = '', color = 'rgba(100,220,255,.14)' }) {
  const ref = useRef(null);
  const move = event => {
    const box = ref.current?.getBoundingClientRect();
    if (!box) return;
    ref.current.style.setProperty('--spot-x', `${event.clientX-box.left}px`);
    ref.current.style.setProperty('--spot-y', `${event.clientY-box.top}px`);
    ref.current.style.setProperty('--spot-color', color);
  };
  return <div ref={ref} onMouseMove={move} className={`ld-spotlight ${className}`}>{children}</div>;
}
