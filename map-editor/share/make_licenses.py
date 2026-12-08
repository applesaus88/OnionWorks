"""THIRD_PARTY_LICENSES.txt for the OnionWorks downloads (user 2026-12-02: "Okay include them").

One plain text file next to the app: who made the editor, the Nintendo line, a list of every third-party part in the download and the licence
text each one asks to be shipped with it. Made from the licence files on this computer (the tools' sources, the .NET package cache); the .NET
packages are read from the tools' own .deps.json so the list is exactly what is built in. Writes share/THIRD_PARTY_LICENSES.txt; make_share.py
copies it into both zips. Run it again after adding or updating a library:   python3 share/make_licenses.py"""
import json, re, sys
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[1]
KIT = EDITOR.parent
OUT = EDITOR / 'share/THIRD_PARTY_LICENSES.txt'
NUGET = Path.home() / '.nuget/packages'
UASSETAPI = KIT.parent / 'pikmin4-decompile/tools/kismet-analyzer/UAssetAPI'
CUE4PARSE = KIT / 'tools/cue4parse'
DEPS_REL = ['tools/uasset-edit/bin/Release/net9.0/uasset-edit.deps.json', 'tools/meshexport/bin/Release/net10.0/meshexport.deps.json']

# .NET packages left out of the downloads (user 2026-12-02 "Yes cut them all"): the tools never load them. Proven 2026-12-02 on the Mac: each
# removed alone, then all together, the exporter wrote byte-identical files for 104 game models / skeletal meshes / textures (glTF, PNG, PSK)
# and uasset-edit passed test_assetclone / assetinspect / classtweaks / gamedata / modenemies / v2. The other packages stay: CUE4Parse loads
# them when it starts (audio and helper types it registers), even though our exports never use them.
DROP_NET = {'Berrysoft.XXTea', 'Blake3', 'BouncyCastle.Cryptography', 'GenericReader', 'IndexRange', 'K4os.Compression.LZ4',
            'K4os.Compression.LZ4.Streams', 'K4os.Hash.xxHash', 'MemoryPack', 'OggVorbisEncoder', 'Oodle.NET', 'OodleSharp',
            'Serilog.Sinks.Console', 'SharpGLTF.Runtime', 'SixLabors.ImageSharp', 'SubstreamSharp', 'VGAudio', 'Zlib-ng.NET', 'ZstdSharp.Port'}


def trim_net(root):
    """take the DROP_NET packages out of a packaged tools folder: their files and their entries in the tools' .deps.json (the .NET host refuses
    to start when a listed file is missing)"""
    gone = []
    for rel in DEPS_REL:
        dj = Path(root) / rel
        d = json.loads(dj.read_text())
        drop = {k for k, v in d['libraries'].items() if v['type'] == 'package' and k.rsplit('/', 1)[0] in DROP_NET}
        files = set()
        for tgt in d['targets'].values():
            for k in list(tgt):
                if k in drop:
                    for sec in ('runtime', 'native', 'runtimeTargets'):
                        files |= set((tgt[k].get(sec) or {}).keys())
                    del tgt[k]
            for v in tgt.values():
                deps = v.get('dependencies') or {}
                for n in list(deps):
                    if n in DROP_NET:
                        del deps[n]
        for k in drop:
            del d['libraries'][k]
        dj.write_text(json.dumps(d, indent=2))
        for f in files:
            p = dj.parent / (f if f.startswith('runtimes/') else f.split('/')[-1])
            if p.exists():
                p.unlink()
                gone.append(p.name)
    return sorted(gone)

MIT = """Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files
(the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge,
publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so,
subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR
ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH
THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE."""

BSD2 = """Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions
are met:

1. Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.
2. Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the
   documentation and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE."""

# packages whose licence is only a web link in their package: the licence named on that page, and its holder (from the package / CUE4Parse NOTICE)
LINK_ONLY = {'K4os.Compression.LZ4': ('MIT', 'Copyright (c) 2017 Milosz Krajewski'), 'K4os.Compression.LZ4.Streams': ('MIT', 'Copyright (c) 2017 Milosz Krajewski'),
             'K4os.Hash.xxHash': ('MIT', 'Copyright (c) 2018 Milosz Krajewski'), 'VGAudio': ('MIT', 'Copyright (c) 2016 Alex Barney')}
# holders missing from a package's own data, taken from CUE4Parse's NOTICE
HOLDER = {'Fmod5Sharp': 'Copyright (c) 2021 Sam Byass', 'Blake3': 'Copyright (c) 2020, Alexandre Mutel'}
# licences given as a file in the package: their name for the list
FILE_KIND = {'SixLabors.ImageSharp': 'Six Labors Split License (Apache-2.0 for a free fan project)', 'FixedMathSharp': 'MIT'}
SKIP = re.compile(r'^(Microsoft|System|runtime|NETStandard)\.')        # parts of .NET itself: tools/dotnet10/LICENSE.txt + ThirdPartyNotices.txt
RULE = '=' * 100


def text(p):
    return Path(p).read_text(encoding='utf-8-sig', errors='replace').strip()


def section(title, body):
    return '%s\n%s\n%s\n\n%s\n\n' % (RULE, title, RULE, body.strip())


def packages(root=None):
    """{name: (sorted versions)} of the .NET packages built into uasset-edit and meshexport (in a packaged folder: what is left in it)"""
    out = {}
    for rel in DEPS_REL:
        for k, v in json.loads(((Path(root) if root else KIT) / rel).read_text())['libraries'].items():
            n, ver = k.rsplit('/', 1)
            if v['type'] == 'package' and not SKIP.match(n) and (root or n not in DROP_NET):
                out.setdefault(n, set()).add(ver)
    return {n: sorted(v) for n, v in sorted(out.items(), key=lambda x: x[0].lower())}


def package_licence(name, ver):
    """(licence name, full text) of one package"""
    d = NUGET / name.lower() / ver
    spec = next(d.glob('*.nuspec'), None)
    s = spec.read_text(encoding='utf-8-sig') if spec else ''
    expr = re.search(r'<license type="expression">([^<]+)', s)
    filel = re.search(r'<license type="file">([^<]+)', s)
    holder = re.search(r'<copyright>([^<]+)', s)
    holder = HOLDER.get(name) or (holder.group(1).strip() if holder else None)
    if not holder:
        a = re.search(r'<authors>([^<]+)', s)
        holder = 'Copyright (c) ' + (a.group(1).strip() if a else name + ' authors')
    files = [p for p in sorted(d.iterdir()) if re.match(r'(licen[cs]e|notice|third-party-notices|thirdpartynotices|copying)', p.name, re.I)] if d.is_dir() else []
    kind = FILE_KIND.get(name) or (expr.group(1).strip() if expr else None) or (LINK_ONLY[name][0] if name in LINK_ONLY else 'see the text below' if filel or files else '?')
    if name in LINK_ONLY:
        holder = LINK_ONLY[name][1]
    if files:
        return kind, '\n\n'.join(text(p) for p in files)
    if kind == 'MIT':
        return kind, holder + '\n\n' + MIT
    if kind == 'BSD-2-Clause':
        return kind, holder + '\n\n' + BSD2
    if kind == 'Apache-2.0':
        return kind, holder + '\n\nLicensed under the Apache License, Version 2.0: the full text is at the end of this file.'
    raise SystemExit('no licence found for %s %s: add it to make_licenses.py' % (name, ver))


def main(root=None, out_file=None):
    """root: a packaged OnionWorks folder (after trim_net) -> its file lists only what is in it; out_file: where to write"""
    OUTF = Path(out_file) if out_file else OUT
    pk = packages(root)
    parts = []
    parts.append("""OnionWorks - a level editor for Pikmin 4

OnionWorks made by
Piook8
Applesaus88
K

Based on Dandori Desktop by Noodl/Chagrilled: https://github.com/Chagrilled/P4-DandoriDesktop
Icon/logo made by epicwade123128
Pikmin 4 Modding Discord server: https://discord.gg/B3C9xsSHeC

Designed and tested by Piook8, Applesaus88 and K; much of the code was written with the AI assistant Claude (Anthropic).

Pikmin is a trademark of Nintendo. OnionWorks is a free fan project and is not made, endorsed or supported by Nintendo. It contains no game
files: it works with your own copy of Pikmin 4. Unreal Engine is a trademark of Epic Games; Unreal Engine 4.26 is not part of this download.

This file lists the software by other people that comes with OnionWorks, and the licence text each of them asks to be shipped with it.

""")
    rows = [('Dandori Desktop (object data layouts, backend/ddtlayout.py)', 'Chagrilled', 'MIT'),
            ('exlaunch (code extras module, map-editor/extras)', 'shadowninja108', 'GPL-2.0'),
            ('retoc (game containers)', 'trumank', 'MIT'), ('repak (.pak files)', 'trumank', 'MIT or Apache-2.0'),
            ('UAssetAPI (tools/uasset-edit)', 'atenfyr', 'MIT'), ('CUE4Parse (tools/meshexport)', 'FabianFG and contributors', 'Apache-2.0'),
            ('three.js (3D view)', 'three.js authors', 'MIT'), ('Electron and Chromium (the window)', 'OpenJS Foundation, The Chromium Authors', 'MIT and others'),
            ('Python and its packages (the editor\'s backend)', 'Python Software Foundation and others', 'PSF and others'),
            ('.NET runtime', '.NET Foundation and contributors', 'MIT')]
    lic_of = {n: package_licence(n, v[-1]) for n, v in pk.items()}
    rows += [('%s %s' % (n, ', '.join(v)), '', lic_of[n][0]) for n, v in pk.items()]
    w = max(len(r[0]) for r in rows) + 2
    parts.append('Included software\n\n' + '\n'.join('  %s%s' % (r[0].ljust(w), r[2] + ('   (' + r[1] + ')' if r[1] else '')) for r in rows) + '\n\n')

    dd = text(EDITOR / 'THIRD_PARTY.md')
    dd = dd[dd.index('MIT License'):dd.index('## three.js')].strip()
    parts.append(section('Dandori Desktop - https://github.com/Chagrilled/P4-DandoriDesktop',
                         'backend/ddtlayout.py follows the byte layouts of Dandori Desktop\'s placement-data readers.\n\n' + dd))
    parts.append(section('exlaunch - https://github.com/shadowninja108/exlaunch - GNU General Public License v2',
                         'The code extras module (map-editor/extras/extras-*.nso) is built from exlaunch. Its complete source, the editor\'s extras code and '
                         'the full licence text are in map-editor/extras/source (licence: map-editor/extras/source/LICENSE; oss-rtld inside it: '
                         'map-editor/extras/source/source/rtld/LICENSE.txt).'))
    parts.append(section('retoc - https://github.com/trumank/retoc', text(KIT / 'tools/retoc_cli-aarch64-apple-darwin/LICENSE')))
    import zipfile
    with zipfile.ZipFile(KIT / 'tools/runtime-src-win/dl/repak.zip') as z:
        parts.append(section('repak - https://github.com/trumank/repak (MIT or Apache-2.0, at your choice; the Apache text is at the end of this file)',
                             z.read('LICENSE-MIT').decode('utf-8', 'replace')))
    parts.append(section('UAssetAPI - https://github.com/atenfyr/UAssetAPI', text(UASSETAPI / 'LICENSE') + '\n\n' + text(UASSETAPI / 'NOTICE.md')))
    parts.append(section('CUE4Parse - https://github.com/FabianFG/CUE4Parse (Apache License 2.0, full text at the end of this file)', text(CUE4PARSE / 'NOTICE')))
    parts.append(section('three.js - https://threejs.org', 'Copyright 2010-2023 Three.js Authors\n\n' + MIT))
    parts.append(section('Electron and Chromium', 'Their licences come with the app: licenses/Electron-LICENSE.txt and licenses/Chromium-LICENSES.html.'))
    parts.append(section('Python and its packages', 'Python: licenses/Python-LICENSE.txt. Each Python package (aiohttp and its helpers, NumPy, SciPy, Pillow, '
                         'texture2ddecoder) keeps its own licence files in its *.dist-info folder in runtime/python (lib/python3.12/site-packages on Mac, '
                         'Lib/site-packages on Windows).'))
    parts.append(section('.NET runtime', 'tools/dotnet10/LICENSE.txt and tools/dotnet10/ThirdPartyNotices.txt.'))
    seen = {}
    for n, v in pk.items():
        kind, body = lic_of[n]
        if body in seen:                                          # the same text as a package above (SkiaSharp's native parts): once
            body = 'The same licence text as %s above.' % seen[body]
        else:
            seen[body] = n
        parts.append(section('%s %s - %s (NuGet package, built into tools/uasset-edit or tools/meshexport)' % (n, ', '.join(v), kind), body))
    apache = text(CUE4PARSE / 'LICENSE')
    assert apache.startswith('Apache License'), 'tools/cue4parse/LICENSE is not the Apache licence'
    parts.append(section('Apache License, Version 2.0 (CUE4Parse, repak, Serilog and the other Apache-2.0 parts above)', apache))
    out = ''.join(parts)
    for needle in (str(KIT.parent), str(Path.home())):
        assert needle not in out, 'the licence file names this computer (%s)' % needle
    OUTF.write_text(out)
    print('%s: %d packages, %.0f KB' % (OUTF.name, len(pk), OUTF.stat().st_size / 1024))


if __name__ == '__main__':
    sys.exit(main(*(sys.argv[1:3])))
