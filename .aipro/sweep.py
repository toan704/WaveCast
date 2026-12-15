#!/usr/bin/env python3
"""AI Pro Design sweep: do bang trinh duyet that (Playwright). Khong dung AI de phan xet, chi do va so sanh.
Dung: python3 sweep.py [--config .aipro/sweep.json] [--only ten_kiem_tra] [--json]
Cau hinh (.aipro/sweep.json):
{
  "base_url": "http://localhost:8090",
  "viewports": {"pc": [1280, 800], "mobile": [390, 844]},
  "setup": [ {"eval": "..."}, {"click": "#btn"}, {"fill": ["#u", "admin"]}, {"wait": 500} ],
  "pages": [ {"name": "shop", "steps": [{"eval": "go('shop')"}, {"wait": 800}]} ],
  "popovers": [ {"name": "dropdown", "before": [{"eval": "go('shop')"}], "trigger": ".c-dd-btn", "selector": ".c-dd-menu.open", "ref": ".btn"} ],
  "timing": [ {"name": "chuyen tab", "click": "#rail .rl:nth-child(2)", "budget_ms": 120} ],
  "modals": [ {"name": "dang nhap", "open": "openAuth('login')", "selector": ".modal"} ],
  "ignore_selectors": [".sr-only"],
  "forbid_state_colors": ["rgb(0, 0, 0)"]
}"""
import json, os, sys, re
from playwright.sync_api import sync_playwright

JS_HEIGHTS = """() => {
  const vis = e => { const r = e.getBoundingClientRect(), c = getComputedStyle(e); return r.width > 4 && r.height > 4 && c.visibility !== 'hidden' && c.display !== 'none' && e.offsetParent !== null; };
  const sel = 'button, input:not([type=checkbox]):not([type=radio]):not([type=hidden]), select, .btn, .inp, .c-dd-btn, .drp-btn';
  const out = [], seen = new Set();
  document.querySelectorAll('*').forEach(p => {
    const kids = [...p.children].filter(k => k.matches(sel) && vis(k) && !k.closest('[data-aipro-skip]'));
    if (kids.length < 2) return;
    const hs = kids.map(k => Math.round(k.getBoundingClientRect().height * 10) / 10);
    const mx = Math.max(...hs), mn = Math.min(...hs);
    if (mx - mn > 1.01) { const id = p.id ? '#' + p.id : p.className ? '.' + String(p.className).split(' ')[0] : p.tagName; if (!seen.has(id + hs)) { seen.add(id + hs); out.push({ where: id, heights: hs, items: kids.map(k => (k.className || k.tagName).toString().split(' ')[0]) }); } }
  });
  return out;
}"""

JS_SCROLL = """() => { const out = [];
  document.querySelectorAll('*').forEach(e => { const c = getComputedStyle(e); if (!/(auto|scroll)/.test(c.overflowY + c.overflowX) || e.offsetParent === null) return;
    const sw = e.offsetWidth - e.clientWidth, sh = e.offsetHeight - e.clientHeight; const w = c.scrollbarWidth; if ((sw > 1 || sh > 1) && w !== 'none') out.push((e.id ? '#' + e.id : '.' + String(e.className).split(' ')[0]) + ' ' + sw + 'x' + sh); });
  return out.slice(0, 20); }"""

JS_CLIP = """() => { const out = [];
  document.querySelectorAll('.row2, .row3, .kv, .modal-body, .sec-b, .card, .seg, table, form').forEach(e => { if (e.offsetParent === null) return; const c = getComputedStyle(e);
    if (/(auto|scroll)/.test(c.overflowX)) return; if (e.scrollWidth > e.clientWidth + 1 && e.tagName !== 'TABLE') out.push((e.id ? '#' + e.id : '.' + String(e.className).split(' ')[0]) + ' ' + e.scrollWidth + '>' + e.clientWidth); });
  document.querySelectorAll('.modal *').forEach(e => { if (e.offsetParent === null) return; const r = e.getBoundingClientRect(); if (r.width > 2 && r.left < -1) out.push('cat-trai ' + (e.className || e.tagName)); });
  return out.slice(0, 12); }"""

JS_OVERFLOW = "() => ({sw: document.documentElement.scrollWidth, iw: innerWidth})"

JS_CLICKABLES = """() => { const vis = e => { const r = e.getBoundingClientRect(); return r.width > 4 && r.height > 4 && e.offsetParent !== null; };
  const L = [], seen = new Set();
  document.querySelectorAll('button, a[href], [onclick], .btn, .icon-btn, .tb-ic, .seg button').forEach((e, i) => { if (!vis(e)) return;
    const k = e.tagName + '.' + String(e.className).split(' ').slice(0, 2).join('.'); if (seen.has(k)) return; seen.add(k); e.setAttribute('data-aipro-i', i); L.push({ i, k }); });
  return L.slice(0, 60); }"""

JS_STYLE = "(i) => { const e = document.querySelector('[data-aipro-i=\"' + i + '\"]'); if (!e) return null; const c = getComputedStyle(e); return { color: c.color, bg: c.backgroundColor, bd: c.borderTopColor + '|' + c.borderLeftColor, bw: c.borderTopWidth, ol: c.outlineStyle + ' ' + c.outlineWidth + ' ' + c.outlineColor, sh: c.boxShadow, primary: /primary/.test(e.className) }; }"

def run_steps(pg, steps):
    for s in steps or []:
        if 'eval' in s: pg.evaluate(s['eval'])
        elif 'click' in s: pg.click(s['click'])
        elif 'fill' in s: pg.fill(s['fill'][0], s['fill'][1])
        elif 'goto' in s: pg.goto(s['goto'])
        elif 'wait' in s: pg.wait_for_timeout(s['wait'])

def parse_rgb(c):
    m = re.findall(r'[\d.]+', c or ''); return [float(x) for x in m[:3]] + [float(m[3]) if len(m) > 3 else 1.0] if len(m) >= 3 else None

def is_dark(rgb): return rgb and rgb[3] > 0.5 and max(rgb[:3]) < 40
def is_red(rgb): return rgb and rgb[3] > 0.5 and rgb[0] > 200 and rgb[1] < 110 and rgb[2] < 110

def main():
    a = sys.argv[1:]; conf = a[a.index('--config') + 1] if '--config' in a else '.aipro/sweep.json'
    only = a[a.index('--only') + 1] if '--only' in a else None; as_json = '--json' in a
    cfg = json.load(open(conf, encoding='utf-8')); res = []; fails = 0
    def add(vp, page, check, ok, detail=''):
        nonlocal fails; res.append({'viewport': vp, 'page': page, 'check': check, 'ok': ok, 'detail': detail}); fails += (not ok)
    with sync_playwright() as p:
        b = p.chromium.launch()
        for vp, (w, h) in cfg.get('viewports', {'pc': [1280, 800], 'mobile': [390, 844]}).items():
            ctx = b.new_context(viewport={'width': w, 'height': h}, has_touch=vp.startswith(('mobile', 'tablet')), is_mobile=vp.startswith(('mobile', 'tablet')), ignore_https_errors=cfg.get('ignore_https_errors', False)); pg = ctx.new_page()
            errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
            pg.goto(cfg['base_url']); pg.wait_for_timeout(cfg.get('boot_wait', 2500)); run_steps(pg, cfg.get('setup'))
            cdp = ctx.new_cdp_session(pg)
            for page in cfg.get('pages', [{'name': 'home', 'steps': []}]):
                run_steps(pg, page.get('steps')); pg.wait_for_timeout(300); n = page['name']
                if not only or only == 'heights':
                    bad = pg.evaluate(JS_HEIGHTS); add(vp, n, 'heights', not bad, json.dumps(bad[:4], ensure_ascii=False))
                if not only or only == 'scrollbar':
                    bad = pg.evaluate(JS_SCROLL); add(vp, n, 'scrollbar', not bad, ', '.join(bad))
                if not only or only == 'clip':
                    bad = pg.evaluate(JS_CLIP); add(vp, n, 'clip(tran/cat chu)', not bad, ', '.join(bad))
                if not only or only == 'overflow':
                    o = pg.evaluate(JS_OVERFLOW); add(vp, n, 'overflow-x', o['sw'] <= o['iw'] + 1, f"{o['sw']}>{o['iw']}")
                if not only or only == 'states':
                    pg.evaluate("()=>{const s=document.createElement('style');s.id='aipro-nt';s.textContent='*,*::before,*::after{transition:none!important}';document.head.appendChild(s)}")
                    cl = pg.evaluate(JS_CLICKABLES); bad = []; doc = cdp.send('DOM.getDocument', {'depth': 0})
                    for it in cl:
                        for st in ('hover', 'active', 'focus'):
                            try:
                                node = cdp.send('DOM.querySelector', {'nodeId': doc['root']['nodeId'], 'selector': f'[data-aipro-i="{it["i"]}"]'})['nodeId']
                                if not node: continue
                                cdp.send('DOM.enable'); cdp.send('CSS.enable'); cdp.send('CSS.forcePseudoState', {'nodeId': node, 'forcedPseudoClasses': [st]})
                                s = pg.evaluate(JS_STYLE, it['i']); cdp.send('CSS.forcePseudoState', {'nodeId': node, 'forcedPseudoClasses': []})
                            except Exception: continue
                            if not s: continue
                            bd = [parse_rgb(x) for x in s['bd'].split('|')]
                            if any(is_dark(x) or is_red(x) for x in bd if x) and float(s['bw'][:-2] or 0) > 0 and not s['primary']: bad.append(f"{it['k']}:{st} vien den/do {s['bd']}")
                            if st == 'focus' and 'none' not in s['ol'].split()[0] and s['ol'].split()[0] != 'none': bad.append(f"{it['k']}:{st} outline {s['ol']}")
                            if s['primary'] and not (parse_rgb(s['color']) and min(parse_rgb(s['color'])[:3]) > 240): bad.append(f"{it['k']}:{st} nut chinh chu {s['color']}")
                            bgc = parse_rgb(s['bg'])
                            if s['primary'] and (not bgc or bgc[3] < 0.5 or min(bgc[:3]) > 235): bad.append(f"{it['k']}:{st} nut chinh mat nen {s['bg']} (R-001)")
                    pg.evaluate("()=>{const s=document.getElementById('aipro-nt');if(s)s.remove()}")
                    add(vp, n, 'states(hover/active/focus)', not bad, '; '.join(sorted(set(bad))[:8]))
            for m in cfg.get('modals', []):
                if only and only != 'modals': continue
                try:
                    pg.evaluate(m['open']); pg.wait_for_timeout(600)
                    r = pg.evaluate("(s)=>{const e=[...document.querySelectorAll(s)].find(x=>x.offsetParent!==null||getComputedStyle(x).position==='fixed');if(!e)return null;const b=e.getBoundingClientRect();return {cx:b.left+b.width/2,cy:b.top+b.height/2,w:b.width,h:b.height,iw:innerWidth,ih:innerHeight,focus:document.activeElement&&document.activeElement.tagName}}", m['selector'])
                    if not r: add(vp, m['name'], 'modal', False, 'khong thay popup'); continue
                    dx = abs(r['cx'] - r['iw'] / 2); dy = abs(r['cy'] - r['ih'] / 2)
                    add(vp, m['name'], 'modal-center', dx < 4 and dy < r['ih'] * 0.12 + 4, f"lech x={dx:.0f} y={dy:.0f}")
                    add(vp, m['name'], 'modal-fit', r['w'] <= r['iw'] and r['h'] <= r['ih'], f"{r['w']:.0f}x{r['h']:.0f} trong {r['iw']}x{r['ih']}")
                    bad = pg.evaluate(JS_CLIP); add(vp, m['name'], 'clip(tran/cat chu)', not bad, ', '.join(bad))
                    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
                except Exception as e: add(vp, m['name'], 'modal', False, str(e)[:120])
            for m in cfg.get('popovers', []):
                if only and only != 'popovers': continue
                vis = "(s)=>{const e=document.querySelector(s);if(!e)return false;const c=getComputedStyle(e),r=e.getBoundingClientRect();return c.display!=='none'&&c.visibility!=='hidden'&&+c.opacity>0.05&&r.width>4&&r.height>4}"
                try:
                    run_steps(pg, m.get('before')); pg.evaluate(m['open']) if m.get('open') else pg.click(m['trigger']); pg.wait_for_timeout(450)
                    add(vp, m['name'], 'popover-opens', pg.evaluate(vis, m['selector']))
                    if m.get('ref') and m.get('trigger'):
                        hs = pg.evaluate("([a,b])=>{const f=q=>[...document.querySelectorAll(q)].find(e=>e.offsetParent!==null);return [f(a).getBoundingClientRect().height,f(b).getBoundingClientRect().height]}", [m['trigger'], m['ref']])
                        add(vp, m['name'], 'popover-trigger-height', abs(hs[0] - hs[1]) < 1.01, f'{hs[0]} vs {hs[1]}')
                    pg.mouse.click(3, 3); pg.wait_for_timeout(500)
                    add(vp, m['name'], 'popover-closes-on-outside-click', not pg.evaluate(vis, m['selector']))
                    pg.evaluate(m['open']) if m.get('open') else pg.click(m['trigger']); pg.wait_for_timeout(450); pg.keyboard.press('Escape'); pg.wait_for_timeout(500)
                    add(vp, m['name'], 'popover-closes-on-esc', not pg.evaluate(vis, m['selector']))
                except Exception as e: add(vp, m['name'], 'popover', False, str(e)[:120])
            for t in cfg.get('timing', []):
                if only and only != 'timing': continue
                try:
                    run_steps(pg, t.get('before')); pg.wait_for_timeout(400)
                    ms = pg.evaluate("(s)=>new Promise(r=>{const e=document.querySelector(s);const t=performance.now();e.click();requestAnimationFrame(()=>requestAnimationFrame(()=>r(performance.now()-t)))})", t['click'])
                    add(vp, t['name'], f"timing<={t['budget_ms']}ms", ms <= t['budget_ms'], f'{ms:.0f}ms'); pg.wait_for_timeout(500)
                except Exception as e: add(vp, t['name'], 'timing', False, str(e)[:120])
            add(vp, '*', 'js-errors', not errs, '; '.join(errs[:3])); ctx.close()
        b.close()
    if as_json: print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        for r in res: print(('OK   ' if r['ok'] else 'FAIL ') + f"[{r['viewport']}] {r['page']:18} {r['check']:28} {r['detail']}")
        print(f"\n{len(res) - fails}/{len(res)} dat, {fails} loi")
    sys.exit(1 if fails else 0)

if __name__ == '__main__': main()
