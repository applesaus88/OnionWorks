"""Parser for the Pikmin 3 'gen text' parameter files (params.txt, anim_define.txt, coll_tree.txt, crystal.txt ...).
Format: values (numbers / "strings") each optionally followed by '# label'; '{' ... '}' groups; '# comment' lines.
parse(text) -> tree of {'items': [...]} where an item is {'v': value, 'label': str|None} or a group {'items': [...], 'label': str|None}.
flatten(tree) -> {'group.label': value} for the labelled scalar values (group names come from the first quoted string of a group)."""
import re

TOK = re.compile(r'\s*(?:(#[^\n]*)|("(?:[^"\\]|\\.)*")|(\{)|(\})|([^\s{}#"]+))')


def parse(text: str):
    root = {'items': []}
    stack = [root]
    pending_comment = None
    for line in text.replace('\r', '').split('\n'):
        pos = 0
        while pos < len(line):
            m = TOK.match(line, pos)
            if not m or m.end() == pos:
                break
            pos = m.end()
            c, s, ob, cb, n = m.groups()
            cur = stack[-1]
            if c is not None:
                lab = c[1:].strip()
                if cur['items'] and 'label_done' not in cur['items'][-1] and 'v' in cur['items'][-1] and cur['items'][-1].get('label') is None and cur['items'][-1].get('line') == line:
                    cur['items'][-1]['label'] = lab
                    cur['items'][-1]['label_done'] = True
                else:
                    pending_comment = lab
            elif ob:
                g = {'items': [], 'label': pending_comment}
                pending_comment = None
                cur['items'].append(g); stack.append(g)
            elif cb:
                if len(stack) > 1:
                    stack.pop()
            else:
                tok = s if s is not None else n
                if s is not None:
                    v = s[1:-1]
                else:
                    try:
                        v = int(n)
                    except ValueError:
                        try:
                            v = float(n)
                        except ValueError:
                            v = n
                cur['items'].append({'v': v, 'label': None, 'line': line})
    for it in _walk(root):
        it.pop('line', None); it.pop('label_done', None)
    return root


def _walk(g):
    for it in g['items']:
        yield it
        if 'items' in it:
            yield from _walk(it)


def _name_of(g):
    for it in g['items']:
        if 'v' in it and isinstance(it['v'], str):
            return it['v']
        break
    return None


def flatten(tree, prefix='', out=None):
    out = {} if out is None else out
    for it in tree['items']:
        if 'items' in it:
            nm = _name_of(it)
            vals = [x['v'] for x in it['items'][1:] if 'v' in x and not x.get('label')]
            if nm and vals and not any('items' in x for x in it['items']) and prefix + nm not in out:
                # a '{ "mName"  # @var(type,mName)  value }' block (class parameters such as mSearchRadius): the value(s) carry no label of their
                # own - before 2026-10-18 these were skipped, so the Phosbat's search / bite / escape numbers never reached params_flat.json
                out[prefix + nm] = vals[0] if len(vals) == 1 else vals
            flatten(it, prefix + (nm + '.' if nm else ''), out)
        elif it.get('label'):
            key = prefix + re.sub(r'\[\d+\]|\(.*\)', lambda m: m.group(0), it['label'])
            if key in out:
                i = 2
                while '%s#%d' % (key, i) in out:
                    i += 1
                key = '%s#%d' % (key, i)
            out[key] = it['v']
    return out


def parse_file(path):
    return parse(open(path, encoding='utf-8', errors='replace').read())
