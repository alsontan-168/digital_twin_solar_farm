const TAU = Math.PI * 2;

// Clockwise from twelve o'clock. Retain the last sector just beyond its edges.
export function sectorAt(x, y, count, deadzone, previous = -1, margin = 0.06) {
  if (Math.hypot(x, y) <= deadzone) return -1;
  const step = TAU / count;
  const angle = Math.atan2(x, -y);
  if (previous >= 0) {
    const delta = angle - previous * step;
    if (Math.abs(Math.atan2(Math.sin(delta), Math.cos(delta))) <= step / 2 + margin) return previous;
  }
  return (Math.round(angle / step) + count) % count;
}

export const point = (r, a) => [r * Math.sin(a), -r * Math.cos(a)];

// A recessed wedge with clipped corners and constant-width seams at both radii.
export function sectorPath(inner, outer, halfAngle) {
  const gap = 2.6;
  const bevel = 3.5;
  const a = halfAngle - gap / outer;
  const b = halfAngle - gap / inner;
  return [
    `M ${point(outer, -a + bevel / outer)}`,
    `A ${outer} ${outer} 0 0 1 ${point(outer, a - bevel / outer)}`,
    `L ${point(outer - bevel, a)} L ${point(inner + bevel, b)} L ${point(inner, b - bevel / inner)}`,
    `A ${inner} ${inner} 0 0 0 ${point(inner, -b + bevel / inner)}`,
    `L ${point(inner + bevel, -b)} L ${point(outer - bevel, -a)} Z`,
  ].join(' ');
}
