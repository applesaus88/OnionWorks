// The big build screen (user 2026-12-06: "When you click the build mod have it appear big on the screen with a loading bar. Same when you click the
// test this level button. Also have a loading bar when export this mod button"): a large percentage, a thick bar, the step the build is on and the
// time so far; the build log is folded away under "Show the build log". Closing the screen does not stop the build.
import { h, dialog } from './util.js';

export function jobView(title, first) {
  const pct = h('div', { class: 'bj-pct' }, '0 %'), step = h('div', { class: 'bj-step' }, 'starting…'), time = h('div', { class: 'muted small bj-time' }, '');
  const fill = h('div', {}), barBox = h('div', { class: 'progress bj-bar' }, fill);
  const status = h('div', { class: 'jobstatus bj-status' }, first || 'Building…');
  const out = h('pre', { class: 'joblog' });
  const log = h('details', { class: 'bj-log' }, h('summary', {}, 'Show the build log'), out);
  const t0 = Date.now();
  const clock = () => { const s = Math.round((Date.now() - t0) / 1000); time.textContent = 'time so far ' + Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0') + '  (closing this does not stop the build)'; };
  clock(); const tick = setInterval(clock, 1000);
  const dlg = dialog(title, h('div', { class: 'bj' }, status, pct, barBox, step, time, log), [{ label: 'Close' }], { cls: 'bigjob' });
  dlg.then(() => clearInterval(tick));
  let last = 0;
  return {
    out, status, dlg,
    progress(p) { if (!p) return; const v = Math.max(last, Math.min(100, +p.pct || 0)); last = v; fill.style.width = v + '%'; pct.textContent = Math.round(v) + ' %'; if (p.step) step.textContent = p.step; },
    addLog(lines) { if (!lines || !lines.length) return; out.textContent += lines.join('\n') + '\n'; out.scrollTop = out.scrollHeight; },
    finish(ok) {
      clearInterval(tick); const s = Math.round((Date.now() - t0) / 1000);
      fill.style.width = '100%'; barBox.classList.toggle('bj-fail', !ok); pct.textContent = ok ? '100 %' : 'failed';
      step.textContent = ok ? 'done' : 'the build stopped - the log below says where'; if (!ok) log.open = true;
      time.textContent = 'took ' + Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
    },
  };
}
