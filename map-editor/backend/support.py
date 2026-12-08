"""Update notice + Report a problem (user 2026-12-08: "Make the update notice and a report a problem that gives me the log zip").

latest(): the newest OnionWorks release on GitHub (applesaus88/OnionWorks), compared with this copy's version. Sends nothing about the
          player: one GET to the GitHub API with a plain 'OnionWorks/<version>' user agent, at most once an hour.
report(): one zip in the Downloads folder with what is needed to find a problem: a short info file (versions, system, the open mod and map,
          the player's own words), the last editor logs (backend output, builds, page errors), the settings and the open mod's / map's files.
          This computer's home folder and account name are replaced in every file ('~' / '<user>').
"""
import json
import os
import platform
import re
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

from . import config

REPO = 'applesaus88/OnionWorks'
_cache = {'t': 0, 'r': None}


def version():
    from . import madewith
    return madewith.version()


def _key(v):
    """'3.0.0-beta.2' -> comparable: numbers first, a release beats its betas, beta 3 beats beta 2"""
    v = (v or '').lstrip('vV')
    main, _, pre = v.partition('-')
    nums = [int(x) if x.isdigit() else 0 for x in main.split('.')] + [0, 0, 0]
    if not pre:
        return (nums[:3], 1, [])
    return (nums[:3], 0, [int(x) if x.isdigit() else x for x in re.split(r'[.\-]', pre)])


def newer(a, b):
    """True when version a is newer than version b"""
    try:
        return _key(a) > _key(b)
    except TypeError:
        return False


def latest(force=False):
    cur = version()
    if not force and _cache['r'] and time.time() - _cache['t'] < 3600:
        return dict(_cache['r'], current=cur)
    req = urllib.request.Request('https://api.github.com/repos/%s/releases/latest' % REPO,
                                 headers={'User-Agent': 'OnionWorks/%s' % cur, 'Accept': 'application/vnd.github+json'})
    try:
        with urllib.request.urlopen(req, timeout=6) as r:
            d = json.load(r)
    except Exception as ex:                                   # offline, GitHub busy: no notice, no error on screen
        return {'current': cur, 'error': str(ex)[:200]}
    tag = d.get('tag_name') or ''
    r = {'latest': tag.lstrip('vV'), 'name': d.get('name') or tag, 'url': d.get('html_url') or 'https://github.com/%s/releases' % REPO,
         'notes': (d.get('body') or '')[:3000]}
    r['newer'] = newer(r['latest'], cur)
    _cache.update(t=time.time(), r=r)
    return dict(r, current=cur)


# ---------------------------------------------------------------- Report a problem
def _scrub(text):
    home = str(Path.home())
    text = text.replace(home, '~').replace(home.replace('\\', '/'), '~')
    user = Path.home().name
    if len(user) >= 3:
        text = re.sub(re.escape(user), '<user>', text, flags=re.I)
    return text


def _logdir():
    d = os.environ.get('P4_LOGDIR')
    if d:
        return Path(d)
    return config.SETTINGS_FILE.parent / 'logs'


def _out_dir():
    if os.environ.get('P4_REPORT_DIR'):                       # tests: never the player's Downloads
        return Path(os.environ['P4_REPORT_DIR'])
    for d in (Path.home() / 'Downloads', Path.home() / 'Desktop', Path.home()):
        if d.is_dir():
            return d
    return Path.home()


def report(note='', project=None, hack=None):
    out = _out_dir() / ('OnionWorks-report-%s.zip' % time.strftime('%Y-%m-%d-%H%M'))
    files = []
    info = ['OnionWorks problem report', '',
            'OnionWorks: %s' % version(),
            'Game version it is made for: %s' % getattr(config, 'GAME_VERSION', '?'),
            'System: %s (%s)' % (platform.platform(), platform.machine()),
            'Python: %s' % sys.version.split()[0],
            'Open mod: %s' % (hack or '-'),
            'Open map: %s' % (project or '-')]
    try:
        from . import install as INS
        info.append('Mods go to: %s' % INS.name())
    except Exception:
        pass
    info += ['', 'What happened (in the player\'s words):', (note or '').strip() or '-']
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('info.txt', _scrub('\n'.join(info) + '\n'))
        files.append('info.txt')
        logs = sorted(_logdir().glob('editor-*.log'))[-3:] if _logdir().is_dir() else []
        for f in logs:                                       # the last 3 starts: this one and the two before (a crash often ended the last one)
            try:
                t = f.read_text(errors='replace')
            except OSError:
                continue
            if len(t) > 8_000_000:
                t = '...(start of the log cut)...\n' + t[-8_000_000:]
            z.writestr('logs/' + f.name, _scrub(t))
            files.append('logs/' + f.name)
        if config.SETTINGS_FILE.exists():
            z.writestr('settings.json', _scrub(config.SETTINGS_FILE.read_text(errors='replace')))
            files.append('settings.json')
        if hack:
            try:
                from . import hacks
                hp = hacks._file(hack)
                data = hp.read_text(errors='replace') if hp.exists() else json.dumps(hacks.load(hack), indent=1)
                z.writestr('mod/%s.json' % _safe(hack), _scrub(data))
                files.append('mod/%s.json' % _safe(hack))
            except Exception as ex:
                z.writestr('mod/could-not-read.txt', _scrub(str(ex)))
        if project:
            pj = config.project_dir(project) / 'project.json'
            if pj.exists() and pj.stat().st_size < 30_000_000:
                z.writestr('map/%s/project.json' % _safe(project), _scrub(pj.read_text(errors='replace')))
                files.append('map/%s/project.json' % _safe(project))
    return {'path': str(out), 'folder': str(out.parent), 'name': out.name, 'size': out.stat().st_size, 'files': files}


def _safe(name):
    return re.sub(r'[^A-Za-z0-9 _.-]+', '-', str(name))[:80]
