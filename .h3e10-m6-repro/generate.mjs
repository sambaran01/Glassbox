import { createHash } from 'node:crypto';
import { writeFileSync } from 'node:fs';
let state = 4267972117 >>> 0;
const draw = () => {
  state = (Math.imul(1664525, state) + 1013904223) >>> 0;
  return state / 0x1_0000_0000;
};
const rows = ['signal,context,target'];
for (let index = 0; index < 256; index += 1) {
  const signal = Number((draw() * 2 - 1).toFixed(6));
  const context = Number((draw() * 2 - 1).toFixed(6));
  const target = signal + 0.45 * context > 0 ? 'positive' : 'negative';
  rows.push(`${signal},${context},${target}`);
}
const csv = `${rows.join('\n')}\n`;
writeFileSync('.h3e10-m6-repro/acceptance.csv', csv);
console.log(JSON.stringify({sha256:createHash('sha256').update(csv).digest('hex'), rows:rows.length-1}));
