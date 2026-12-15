#!/usr/bin/env python3
"""AI Pro Design lint: kiem tra co hoc cac luat giao dien. Khong can AI, khong can trinh duyet.
Dung: python3 lint.py [thu_muc_du_an] [--config .aipro/config.json] [--json]
Thoat 1 neu co loi muc 'error'. Them luat moi: them mot ham vao RULES o cuoi file."""
import json, os, re, sys, fnmatch

EXT = {'.css', '.js', '.html', '.htm', '.jsx', '.tsx', '.ts', '.vue', '.svelte'}
DEFAULT = {
    'include': ['static', 'src', 'public', 'app', 'web', 'frontend'],
    'ignore': ['node_modules', '.git', 'dist', 'build', '__pycache__', '*.min.js', '*.min.css', 'vendor', 'mockup', 'ecc', '.aipro'],
    'forbid_state_colors': r'(#0{3,6}\b|#111\b|#0b0b0b|\bblack\b|\bred\b|var\(--(red|danger)\))',
    'control_selectors': r'(^|[\s>,.#])(btn|button|input|select|inp|ctrl|control|tb-ic|icon-btn|c-dd-btn|drp-btn)\b',
    'height_var': 'var(--h-ctrl',
    'rules': {},   # {"ten-luat": "off"|"warn"|"error"}
}
LEVEL = {}  # ten luat -> muc mac dinh

def rule(name, level='error'):
    def deco(fn):
        fn.rule = name; LEVEL[name] = level; RULES.append(fn); return fn
    return deco
RULES = []

def line_of(text, pos): return text.count('\n', 0, pos) + 1

def css_blocks(text):
    """Tra ve (selector, body, vi_tri) cho cac khoi CSS don gian (ke ca ben trong @media)."""
    t = re.sub(r'/\*.*?\*/', lambda m: ' ' * len(m.group(0)), text, flags=re.S)
    for m in re.finditer(r'([^{}@][^{}]*)\{([^{}]*)\}', t):
        yield m.group(1).strip(), m.group(2), m.start()

@rule('no-native-title')
def r_title(f, text, cfg):
    if not f.endswith(('.js', '.html', '.htm', '.jsx', '.tsx', '.vue', '.svelte')): return
    for m in re.finditer(r'(?<![\w-])title\s*=\s*(["\'])', text):
        pre = text[max(0, m.start() - 12):m.start()]
        if re.search(r'<(svg|style)\s*$|<$', pre) is None and not re.search(r'<title', text[max(0, m.start() - 6):m.start() + 6]):
            yield line_of(text, m.start()), 'Tooltip mac dinh cua trinh duyet (title=). Dung data-tip + aria-label.'
    for m in re.finditer(r'setAttribute\(\s*[\'"]title[\'"]', text):
        yield line_of(text, m.start()), 'setAttribute("title") tao tooltip mac dinh. Dung data-tip.'

@rule('no-native-dialog')
def r_dialog(f, text, cfg):
    if not f.endswith(('.js', '.html', '.jsx', '.tsx', '.vue', '.svelte')): return
    for m in re.finditer(r'(?<![\w.$])(alert|confirm|prompt)\s*\(', text):
        s = text[max(0, m.start() - 30):m.start()]
        if re.search(r'(function\s+|\.|=\s*|\bconst\s+|\bvar\s+|\blet\s+)$', s): continue
        yield line_of(text, m.start()), f'{m.group(1)}() la hop thoai mac dinh. Dung toast/confirmBox cua kit.'

@rule('no-native-picker')
def r_picker(f, text, cfg):
    if not f.endswith(('.js', '.html', '.htm', '.jsx', '.tsx', '.vue', '.svelte')): return
    for m in re.finditer(r'type\s*[=:]\s*[\'"]?(datetime-local|date|time|month|week|color)\b', text):
        yield line_of(text, m.start()), f'type={m.group(1)} dung bo chon mac dinh cua trinh duyet. Dung bo chon cua kit.'

@rule('no-emoji')
def r_emoji(f, text, cfg):
    if f.endswith('.css'): return
    for m in re.finditer('[\U0001F300-\U0001FAFF☀-➿⭐⬆✅❌✨]', text):
        yield line_of(text, m.start()), 'Emoji. Dung icon SVG cua kit.'

@rule('no-middot', 'warn')
def r_middot(f, text, cfg):
    if f.endswith('.css'): return
    for m in re.finditer(r'[A-Za-z0-9À-ỹ\)] · [A-Za-z0-9À-ỹ\(]', text):
        yield line_of(text, m.start()), 'Dau cham giua ngan cach chu. Dung dau phay hoac cot rieng.'

@rule('no-state-border-black-red')
def r_state(f, text, cfg):
    if not f.endswith('.css'): return
    bad = re.compile(cfg['forbid_state_colors'], re.I)
    for sel, body, pos in css_blocks(text):
        if not re.search(r':(hover|focus|focus-visible|active)\b', sel): continue
        for d in re.finditer(r'(border(?:-[a-z]+)*|outline(?:-[a-z]+)*)\s*:\s*([^;}]+)', body):
            if bad.search(d.group(2)):
                yield line_of(text, pos), f'"{sel[:60]}" doi {d.group(1)} sang den/do khi hover/focus/active. Trang thai dung token --hov-bd.'
                break

@rule('no-hardcoded-control-height')
def r_height(f, text, cfg):
    if not f.endswith('.css'): return
    pat = re.compile(cfg['control_selectors'])
    for sel, body, pos in css_blocks(text):
        if not pat.search(sel) or re.search(r'checkbox|radio|textarea|thumb|\bfeat\b', sel): continue
        m = re.search(r'(?<![-\w])(height|min-height)\s*:\s*(\d+(\.\d+)?px)', body)
        if m and 'line-height' not in m.group(0): yield line_of(text, pos), f'"{sel[:50]}" dat {m.group(1)}:{m.group(2)} cung. Dung var(--h-ctrl) / var(--h-ctrl-sm).'

@rule('no-reduced-motion-opt-out')
def r_rm(f, text, cfg):
    if not f.endswith('.css'): return
    for m in re.finditer(r'@media[^{]*prefers-reduced-motion', text):
        yield line_of(text, m.start()), 'Chan animation theo tuy chon he dieu hanh. Chu du an yeu cau animation luon chay (xem DECISIONS).'

@rule('no-forced-display-on-popup')
def r_popdisp(f, text, cfg):
    """display:block/flex !important tren popup/menu ma khong gan voi .open lam popup luon hien (loi 'bam ra ngoai van hien')."""
    if not f.endswith('.css'): return
    for sel, body, pos in css_blocks(text):
        if not re.search(r'(pop|menu|dropdown|tooltip|sheet)', sel, re.I): continue
        if re.search(r'\.(open|show|active|on|is-open)\b|:not\(|\[hidden\]|\[open\]', sel): continue
        if re.search(r'(^|[;\s])display\s*:\s*(block|flex|grid|inline-block)\s*!important', body):
            yield line_of(text, pos), f'"{sel[:60]}" ep display !important khong gan voi .open: popup se khong dong duoc. Dung ".x.open {{display:..}}" va ".x:not(.open){{display:none}}".'

@rule('no-bounce-easing', 'warn')
def r_bounce(f, text, cfg):
    if not f.endswith(('.css', '.js')): return
    for m in re.finditer(r'cubic-bezier\(\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\)', text):
        y1, y2 = float(m.group(2)), float(m.group(4))
        if y1 > 1.05 or y2 > 1.05 or y1 < -0.05 or y2 < -0.05:
            yield line_of(text, m.start()), 'Easing vuot [0,1] se nay (bounce). Dung --ease-apple.'

@rule('no-autofocus', 'warn')
def r_auto(f, text, cfg):
    if not f.endswith(('.js', '.html', '.htm', '.jsx', '.tsx', '.vue', '.svelte')): return
    for m in re.finditer(r'\bautofocus\b', text):
        yield line_of(text, m.start()), 'autofocus mo ban phim tren mobile va phong to trang. Chi focus khi nguoi dung chu dong cham.'

@rule('no-small-input-font', 'warn')
def r_ios(f, text, cfg):
    if not f.endswith('.css'): return
    for sel, body, pos in css_blocks(text):
        if re.search(r'(^|[\s,>])(input|textarea|select|\.inp)\b', sel):
            m = re.search(r'font-size\s*:\s*(\d+(\.\d+)?)px', body)
            if m and float(m.group(1)) < 16 and '@media' not in sel and 'maximum-scale' not in text:
                yield line_of(text, pos), f'Input {m.group(1)}px < 16px se lam iOS tu phong to khi focus. Ap 16px tren mobile hoac khoa viewport.'
                return

@rule('no-visible-scrollbar-hint', 'warn')
def r_sb(f, text, cfg):
    if not f.endswith('.css'): return
    if re.search(r'overflow(-y|-x)?\s*:\s*(auto|scroll)', text) and not re.search(r'scrollbar-width\s*:\s*none|::-webkit-scrollbar', text):
        yield 1, 'Co overflow auto/scroll nhung khong an thanh cuon (scrollbar-width:none + ::-webkit-scrollbar).'

def walk(root, cfg):
    inc = [os.path.join(root, d) for d in cfg['include'] if os.path.isdir(os.path.join(root, d))] or [root]
    for base in inc:
        for dp, dn, fn in os.walk(base):
            dn[:] = [d for d in dn if not any(fnmatch.fnmatch(d, p) for p in cfg['ignore'])]
            for n in fn:
                if os.path.splitext(n)[1].lower() in EXT and not any(fnmatch.fnmatch(n, p) for p in cfg['ignore']):
                    yield os.path.join(dp, n)

def main():
    a = sys.argv[1:]; root = '.'; conf = None; as_json = '--json' in a
    if '--config' in a: conf = a[a.index('--config') + 1]
    pos = [x for i, x in enumerate(a) if not x.startswith('--') and (i == 0 or a[i - 1] != '--config')]
    if pos: root = pos[0]
    cfg = json.loads(json.dumps(DEFAULT)); p = conf or os.path.join(root, '.aipro', 'config.json')
    if os.path.exists(p): cfg.update({k: v for k, v in json.load(open(p, encoding='utf-8')).items() if k != 'rules'}); cfg['rules'] = json.load(open(p, encoding='utf-8')).get('rules', {})
    out = []; err = 0
    for f in walk(root, cfg):
        try: text = open(f, encoding='utf-8', errors='ignore').read()
        except Exception: continue
        for r in RULES:
            lv = cfg['rules'].get(r.rule, LEVEL[r.rule])
            if lv == 'off': continue
            seen = set()
            for ln, msg in r(f, text, cfg) or []:
                if (ln, msg) in seen: continue
                seen.add((ln, msg)); out.append({'file': os.path.relpath(f, root), 'line': ln, 'rule': r.rule, 'level': lv, 'msg': msg}); err += lv == 'error'
    if as_json: print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        for o in sorted(out, key=lambda x: (x['level'], x['rule'], x['file'], x['line'])): print(f"{o['level'].upper():5} {o['rule']:28} {o['file']}:{o['line']}  {o['msg']}")
        by = {}
        for o in out: by[o['rule']] = by.get(o['rule'], 0) + 1
        print(f"\n{len(out)} vi pham ({err} loi): " + (', '.join(f'{k}={v}' for k, v in sorted(by.items())) or 'sach'))
    sys.exit(1 if err else 0)

if __name__ == '__main__': main()
