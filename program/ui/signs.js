// The drawings beside the choices. A size is drawn as the part it fills of the largest one on offer.

import { svg } from "./core.js";

const SHAPES = {
  music: ["M2 7.5v3M6 4.5v9M10 1.5v15M14 6v6M18 3v12M22 5v8M26 7v4M30 8v2"],
  picture: ["M3.25.75h25.5a2.5 2.5 0 0 1 2.5 2.5v11.5a2.5 2.5 0 0 1-2.5 2.5H3.25a2.5 2.5 0 0 1-2.5-2.5V3.25A2.5 2.5 0 0 1 3.25.75z", "m1.5 14 7.5-6.5 6.5 6 4-3.5 6.5 6", "M21.5 5.5h.01"],
  subtitles: ["M3.25.75h25.5a2.5 2.5 0 0 1 2.5 2.5v11.5a2.5 2.5 0 0 1-2.5 2.5H3.25a2.5 2.5 0 0 1-2.5-2.5V3.25A2.5 2.5 0 0 1 3.25.75z", "M6.5 12.25H16m4 0h5.5"],
};

const drawing = (height, ...shapes) => svg("svg", { class: "sign", viewBox: `0 0 32 ${height}`, width: 32, height, "aria-hidden": "true" }, ...shapes);

export const sign = kind => drawing(18, ...SHAPES[kind].map(d => svg("path", { d })));

export function sizeSign(lines, largest, tall = false) {
  const [width, height] = tall ? [18, 30] : [32, 18], left = (32 - width) / 2, gap = 3.5;
  const share = Math.min(1, lines / largest), wide = Math.max(3, (width - 2 * gap) * share), high = Math.max(2, (height - 2 * gap) * share);
  return drawing(height,
    svg("rect", { x: left + .75, y: .75, width: width - 1.5, height: height - 1.5, rx: 2.5 }),
    svg("rect", { class: "filled", x: left + gap, y: height - gap - high, width: wide, height: high, rx: Math.min(1.25, high / 2) }));
}
