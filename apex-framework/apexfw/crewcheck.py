"""Apex Crew test check (2026-10-26): reads the newest Ryujinx log and reports, per feature of the night build, whether its proof line appeared.

    python3 -m apexfw.crewcheck            (newest log)
    python3 -m apexfw.crewcheck <log>

Features: the code mod apex-crew (subsdk6: status rule + damage trace) and what the data mods change (only visible in game: the list says what to look at).
"""
import re, sys
from pathlib import Path
from .testplan import newest_log

CHECKS = [
    ('credits', r'\[crew\] Pikmin 4: Apex Crew test mod by piook', 'the code mod loaded (credits intact)'),
    ('build', r'\[apex\] build apex-crew', 'which build this log is from'),
    ('installed', r'\[crew\] installed: status rule', 'the damage hook is on (game version and data layout matched)'),
    ('not installed', r'\[crew\] (damage function differs|signature missing|data layout differs)', 'a reason the hook was NOT installed'),
    ('names', r'\[crew\] enemy names ready: (\d+) of (\d+)', 'the elemental enemy list was built at the first hit'),
    ('blocked', r'\[crew\] blocked: (\w+) -> (\w+) \((\w+)\)', 'status rule: a hit on an elemental enemy was cancelled'),
    ('hit', r'\[crew\] hit: (\w+) -> cid', 'trace: Pikmin hits that go through the damage function'),
    ('non-pikmin', r'\[crew\] hit by a non-Pikmin', 'trace: bombs, captains and other attackers'),
]
WATCH = [
    'Purple: carries 5 (was 10), weighs 5, carry speed 0.25, throw height 55, attack 10',
    'Rock: carry 2, weight 2, carry speed 0.5, throw height 60, attack 25',
    'White: carry speed 2, poison when eaten 50 (enemies that eat Whites take half the poison damage)',
    'Winged: carry speed 1.25, throw height 80; Ice: attack 1, and now safe in water; Glow: attack 7 and dies in every hazard',
    'Captains: one third of the normal health (13.3 of 40) - a few hits knock a captain down',
    'apex-crew-nooatchi (experiment): does Oatchi still appear at the start of a day? If anything breaks, switch only this mod off',
]


def main(argv):
    log = Path(argv[1]) if len(argv) > 1 else newest_log()
    if not log or not log.exists():
        print('no Ryujinx log found'); return 1
    text = log.read_text(errors='ignore')
    print('log:', log)
    for name, rx, what in CHECKS:
        hits = re.findall(rx, text)
        state = 'SEEN x%d' % len(hits) if hits else 'NOT SEEN'
        print('  %-14s %-11s %s' % (name, state, what))
        if name == 'blocked' and hits:
            pairs = {}
            for t, e, el in hits:
                pairs[(t, e, el)] = pairs.get((t, e, el), 0) + 1
            for (t, e, el), n in sorted(pairs.items()):
                print('      %s -> %s (%s) x%d' % (t, e, el, n))
    crash = re.findall(r'(?i)(unhandled exception|guest stack trace|EXL_ABORT|abort)', text)
    print('  crashes        %s' % ('FOUND x%d - look at the end of the log' % len(crash) if crash else 'none'))
    print('In game, look at:')
    for w in WATCH:
        print('  -', w)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
