"""Enemy audio: a new Wwise soundbank (cloned structure, Pikmin 3 waves as Wwise PCM), event/bank/table assets, and the class edit that points the enemy at its own sound table.
Enemy json:  "audio": {"bank": "Crushblat", "sounds": {"shell": {"wave": 1653, "slot": 0}}, "rows": {"PS_eft_GateRockS00_Break00": "shell", "VoDamage": "shell"}}
 slot = which of the three template events (Break, Fall, HitGround) carries the sound.   Returns (class ops, loose files {path in pak: bytes})."""
import sys, json, shutil, wave
from pathlib import Path

FW = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(FW / 'tools/p4audio'))
import bankclone as BC
import numpy as np

TPL = FW / 'data/audio_tpl'
AUDIO = '/Game/Carrot4/Audio'
SLOTS = [('Break', 1662653074), ('Fall', 3331464558), ('HitGround', 325330205)]       # template events in AkB_Object_IwakkoCrystal.bnk (ids of the Iwakko Crystal events)


def wem_of(wav_path, volume=1.0):
    w = wave.open(str(wav_path))
    s = np.frombuffer(w.readframes(w.getnframes()), '<i2')
    if volume != 1.0:                                       # the definition's audio.volume (e.g. 0.5 = half as loud): samples scaled
        s = np.clip(s.astype(np.float32) * float(volume), -32768, 32767).astype('<i2')
    ch = w.getnchannels()
    return BC.pcm_wem(s, w.getframerate(), ch), len(s) / ch / w.getframerate()


def build(d, stage, work, uasset_edit, log):
    """audio: {bank, source: folder under work/audio with <key>.wav (+ manifest.json), sounds: [keys] or "*", rows: {extra row name: key}}
    One Wwise event + one sound-table row per sound (row name = key); extra rows (e.g. an effect name) point at a sound's event."""
    a = d.get('audio')
    if not a:
        return [], {}
    nm = a['bank']
    bank = 'AkB_Enemy_' + nm
    work = Path(work); work.mkdir(parents=True, exist_ok=True)
    src = FW / 'work/audio' / a.get('source', 'p3frog')
    keys = sorted(p.stem for p in src.glob('*.wav')) if a.get('sounds', '*') == '*' else list(a['sounds'])
    sounds, durs = [], {}
    for k in keys:
        wem, dur = wem_of(src / (k + '.wav'), float(a.get('volume', 1.0)))
        sounds.append(('AkE_Play_%s_%s' % (nm, k), wem)); durs[k] = dur
    bnk, info = BC.build_bank((TPL / 'AkB_Object_IwakkoCrystal.bnk').read_bytes(), bank, sounds)
    loose = {'Carrot4/Content/WwiseAudio/Switch/%s.bnk' % bank: bnk}
    content = stage / 'Carrot4/Content/Carrot4/Audio'
    bdst = content / 'Bank' / (bank + '.uasset'); bdst.parent.mkdir(parents=True, exist_ok=True)
    uasset_edit(TPL / 'AkB_Enemy_Iwakko.uasset', bdst, [
        {'op': 'rename_package', 'from': 'AkB_Enemy_Iwakko', 'to': bank},
        {'op': 'set_nested_value', 'export': bank, 'path': ['ShortID'], 'value': info['bank_id']}], work / 'bank')
    for k in keys:
        en = 'AkE_Play_%s_%s' % (nm, k)
        edst = content / 'Event/Enemy' / nm / (en + '.uasset'); edst.parent.mkdir(parents=True, exist_ok=True)
        uasset_edit(TPL / 'AkE_Play_IwakkoCrystal_Break.uasset', edst, [
            {'op': 'rename_package', 'from': 'AkB_Object_IwakkoCrystal', 'to': bank},
            {'op': 'rename_package', 'from': 'Event/Object/IwakkoCrystal', 'to': 'Event/Enemy/' + nm},
            {'op': 'rename_package', 'from': 'AkE_Play_IwakkoCrystal_Break', 'to': en},
            {'op': 'set_nested_value', 'export': en, 'path': ['ShortID'], 'value': info['events'][en]},
            {'op': 'set_nested_value', 'export': en + '.AkAudioEventData_1', 'path': ['MinimumDuration'], 'value': round(durs[k], 4)},
            {'op': 'set_nested_value', 'export': en + '.AkAudioEventData_1', 'path': ['MaximumDuration'], 'value': round(durs[k], 4)}], work / ('ev_' + k))
    tname = 'DT_AudioData_' + nm
    tdst = content / 'AudioData' / (tname + '.uasset'); tdst.parent.mkdir(parents=True, exist_ok=True)
    tops = [{'op': 'rename_package', 'from': 'DT_AudioData_Iwakko', 'to': tname}]          # the table asset itself is always cloned from the Iwakko template
    have = set(a.get('_existing_rows', ['CarryUp', 'Haneage', 'Jump', 'PS_eft_Iwakko_CrystalBreak00', 'VoAttack', 'VoDamage', 'VoGiveUp', 'VoWait', 'Walk', 'JoinWork', 'CarryLand', 'Freeze', 'FreezeReleaseSign', 'FreezeRelease', 'PS_eft_Cmn_FreezeEndDeadM00']))
    rows = {k: k for k in keys}
    rows.update(a.get('rows') or {})
    for row, key in rows.items():
        if key not in keys:
            raise ValueError('audio row %s -> unknown sound %s' % (row, key))
        en = 'AkE_Play_%s_%s' % (nm, key)
        if row not in have:
            tops.append({'op': 'clone_row', 'src': 'PS_eft_Iwakko_CrystalBreak00', 'name': row})
        tops.append({'op': 'set_row_import', 'row': row, 'prop': 'AudioEvent', 'package': '%s/Event/Enemy/%s/%s' % (AUDIO, nm, en), 'object': en,
                     'class_package': '/Script/AkAudio', 'class': 'AkAudioEvent'})
    uasset_edit(TPL / 'DT_AudioData_Iwakko.uasset', tdst, tops, work / 'table')
    log('  audio: bank %s (%d KB, %d media), %d events, table %s, %d rows' % (bank, len(bnk) // 1024, info['media'], len(keys), tname, len(rows)))
    return [{'op': 'rename_package', 'from': a.get('hostTable', 'DT_AudioData_Iwakko'), 'to': tname}], loose       # the class: its host table -> ours
