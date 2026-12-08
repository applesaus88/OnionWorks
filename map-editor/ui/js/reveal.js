// Debug switch (user 2026-12-02: "Maybe it is good to have a debug option to reveal everything I say hide"): Help > Debug: show hidden options.
// Everything hidden at the user's request checks revealHidden(): the setup's ExeFS + Apex creatures steps, the Cave builder (and its random cave),
// the random challenge / battle arena makers, From a mod and Game changes in the map chooser. Kept per computer in this browser profile.
const KEY = 'onionworks-reveal-hidden';
export function revealHidden() {
  try { return localStorage.getItem(KEY) === '1'; } catch { return false; }
}
export function setRevealHidden(on) {
  try { if (on) localStorage.setItem(KEY, '1'); else localStorage.removeItem(KEY); } catch { /* private window: stays as it is */ }
}
