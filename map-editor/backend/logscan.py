"""Emulator log helper (DESIGN_V2 T5; Ryujinx, and Eden-type emulators since 2026-12-02): reads a log, finds what looks like a crash / mod problem and explains it with what we have learned so far."""
import re
from pathlib import Path
from . import config

KNOWN = [
    (r"Can't find ClassConstructor", 'The game could not construct a class at boot: usually a property was added to a shared BASE class (GPikminBase, GDweevilBase ...) or a class file is broken. Edit child classes only; revert the last Pikmin/enemy blueprint edits.'),
    (r'ImportText|UScriptStruct::ImportText', 'A value could not be parsed while loading a level: typically an edit to a shared base class or a wrong enum text. Remove the last blueprint edits and try again.'),
    (r'\[patches\].*NOTHING patched', 'The code mod found different instructions than expected: the game is not Pikmin 4 v1.1.1, so none of the code patches were applied.'),
    (r'\[patches\].*installed', 'The code patch mod loaded and applied its patches.'),
    (r'Undefined System Call|Svc Id 0x7[45]', 'Real Switch: the code mod needs the patched exefs/main.npdm (the code patch manager adds it to every release).'),
    (r'LayeredFS patches applied|patches applied successfully', 'The emulator applied your mod\'s romfs files.'),
    (r'Fatal error|Assertion failed|check\(.*\) failed', 'The game hit a fatal engine error. The lines around it name the asset or function.'),
    (r'UnhandledException|System\.\w*Exception', 'The emulator itself raised an exception (not necessarily the mod).'),
    (r'ServiceNotImplemented', 'The emulator lacks a system service the game called (emulator limitation, not the mod).'),
    (r'IoStore|ucas|utoc', 'A container (mod pak) message: check that the pak index is unique (Build tab) and the files were not truncated.'),
]


def analyze(text: str, limit=60):
    lines = text.splitlines()
    out, seen = [], set()
    for i, ln in enumerate(lines):
        for pat, why in KNOWN:
            if re.search(pat, ln):
                key = (pat, ln[:80])
                if key in seen:
                    continue
                seen.add(key)
                ctx = lines[max(0, i - 1):i + 3]
                out.append({'line': i + 1, 'text': ln.strip()[:240], 'explanation': why, 'context': [c.strip()[:200] for c in ctx]})
                break
        if len(out) >= limit:
            break
    tail = [l.strip()[:200] for l in lines[-12:]]
    return {'lines': len(lines), 'findings': out, 'tail': tail,
            'tip': None if lines else where()}


def where():
    """where the log of the emulator the mods go to is, in plain words"""
    from . import install as INS
    d = INS.emu_data()
    if d:
        return 'The log is empty. %s writes its log to %s (the newest is %s_log.txt).' % (INS.name(), d / 'log', d.name.lower())
    return 'The log is empty. Enable it in the emulator: Options > Settings > Logging > "Enable Logging to File"; logs are in %s.' % (config.RYUJINX / 'Logs')
