#!/usr/bin/env python3
"""Render a grouped stack/architecture diagram as a self-contained HTML file with inline SVG.

Usage: render_stack.py spec.json [-o out.html] [--theme light|dark|auto] [--direction LR|TB]
Spec: {"title": str, "direction": "LR"|"TB", "groups": [{"name", "nodes": [{"id","label","sub"?,"icon"?}]}],
       "edges": [[from_id, to_id, label?], ...]}
icon: simple-icons slug (e.g. "postgresql"), an http(s) URL, or a local .svg path (inlined).
Standard library only."""
import argparse, base64, html, json, pathlib, sys

NODE_W, NODE_H, GAP, GROUP_PAD, HEADER = 190, 64, 22, 18, 34
COL_GAP = 90

def esc(s): return html.escape(str(s), quote=True)

def icon_href(icon):
    if not icon: return None
    if icon.startswith(("http://", "https://")): return icon
    p = pathlib.Path(icon)
    if p.suffix.lower() == ".svg" and p.exists():
        return "data:image/svg+xml;base64," + base64.b64encode(p.read_bytes()).decode()
    return f"https://cdn.simpleicons.org/{icon}"

def layout(spec, direction):
    pos, boxes = {}, []
    x = y = 40
    for g in spec["groups"]:
        n = len(g["nodes"])
        if direction == "LR":
            gw = NODE_W + 2 * GROUP_PAD
            gh = HEADER + n * NODE_H + (n - 1) * GAP + 2 * GROUP_PAD
            boxes.append((g["name"], x, 40, gw, gh))
            for i, node in enumerate(g["nodes"]):
                pos[node["id"]] = (x + GROUP_PAD, 40 + HEADER + GROUP_PAD + i * (NODE_H + GAP), node)
            x += gw + COL_GAP
        else:
            gw = n * NODE_W + (n - 1) * GAP + 2 * GROUP_PAD
            gh = HEADER + NODE_H + 2 * GROUP_PAD
            boxes.append((g["name"], 40, y, gw, gh))
            for i, node in enumerate(g["nodes"]):
                pos[node["id"]] = (40 + GROUP_PAD + i * (NODE_W + GAP), y + HEADER + GROUP_PAD, node)
            y += gh + COL_GAP
    width = max(b[1] + b[3] for b in boxes) + 40
    height = max(b[2] + b[4] for b in boxes) + 40
    return pos, boxes, width, height

def route_edges(spec, pos, boxes, direction):
    """Orthogonal routing in flow/cross coordinates (flow = x for LR, y for TB).
    adjacent forward -> elbow in the gap; skip/backward/same-group -> detour through a
    channel beyond all groups so lines never pass through nodes. Returns [(path, label_xy, text)]."""
    lr = direction == "LR"
    col = {}
    for gi, g in enumerate(spec["groups"]):
        for n in g["nodes"]: col[n["id"]] = gi
    fsize, csize = (NODE_W, NODE_H) if lr else (NODE_H, NODE_W)
    def fc(nid):
        x, y, _ = pos[nid]
        return (x, y) if lr else (y, x)
    def xy(f, c): return (f, c) if lr else (c, f)
    def gap_after(gi):   # flow coordinate of the gap after group gi
        _, bx, by, bw, bh = boxes[gi]
        return (bx + bw if lr else by + bh) + COL_GAP / 2
    def gap_before(gi):
        _, bx, by, _, _ = boxes[gi]
        return (bx if lr else by) - COL_GAP / 2
    far = max((b[2] + b[4]) if lr else (b[1] + b[3]) for b in boxes)  # cross extent of all groups
    gap_use, chan_use, out = {}, [0], []
    # count edges per (node, side) first so ports can be spread evenly along that side
    side_total, side_seen = {}, {}
    def sides(a, b):
        ca, cb = col[a], col[b]
        if cb > ca: return ("R", "L")
        if cb < ca: return ("L", "R")
        return ("R", "R")
    for e in spec.get("edges", []):
        if e[0] in pos and e[1] in pos:
            sa, sb = sides(e[0], e[1])
            side_total[(e[0], sa)] = side_total.get((e[0], sa), 0) + 1
            side_total[(e[1], sb)] = side_total.get((e[1], sb), 0) + 1
    def port(nid, side):
        n = side_total[(nid, side)]; i = side_seen.get((nid, side), 0); side_seen[(nid, side)] = i + 1
        return 0 if n == 1 else (i - (n - 1) / 2) * min(14, (csize - 20) / (n - 1))
    def stagger(key):
        k = gap_use.get(key, 0); gap_use[key] = k + 1
        return (k % 2 * 2 - 1) * (k + 1) // 2 * 10 if k else 0
    for e in spec.get("edges", []):
        a, b = e[0], e[1]
        if a not in pos or b not in pos:
            sys.exit(f"edge references unknown node: {a} -> {b}")
        (af, ac), (bf, bc) = fc(a), fc(b)
        ca, cb = col[a], col[b]
        sa, sb = sides(a, b)
        amid, bmid = ac + csize / 2 + port(a, sa), bc + csize / 2 + port(b, sb)
        if cb == ca + 1:                      # adjacent forward
            g = gap_after(ca) + stagger(("g", ca))
            pts = [(af + fsize, amid), (g, amid), (g, bmid), (bf - 6, bmid)]
            lab = (g, (amid + bmid) / 2)
        elif cb == ca - 1:                    # adjacent backward: left side -> right side
            g = gap_after(cb) + stagger(("g", cb))
            pts = [(af, amid), (g, amid), (g, bmid), (bf + fsize + 6, bmid)]
            lab = (g, (amid + bmid) / 2)
        else:                                 # skip, long backward, or same group: use a channel
            chan_use[0] += 1
            ch = far + 18 * chan_use[0]
            g1 = (gap_after(ca) if cb > ca else gap_before(ca)) + stagger(("g", ca, "c"))
            g2 = (gap_before(cb) if cb > ca else gap_after(cb)) + stagger(("g", cb, "c"))
            if cb == ca:
                g1 = g2 = gap_after(ca) + stagger(("g", ca, "s"))
            sf = af + fsize if g1 > af else af
            tf = bf - 6 if g2 < bf else bf + fsize + 6
            pts = [(sf, amid), (g1, amid), (g1, ch), (g2, ch), (g2, bmid), (tf, bmid)]
            lab = ((g1 + g2) / 2, ch)
        p = [xy(f, c) for f, c in pts]
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in p)
        out.append((d, xy(*lab), e[2] if len(e) > 2 else ""))
    extra = 18 * chan_use[0] + (24 if chan_use[0] else 0)
    return out, extra

def render(spec, theme, direction):
    pos, boxes, W, H = layout(spec, direction)
    routed, extra = route_edges(spec, pos, boxes, direction)
    if direction == "LR": H += extra
    else: W += extra
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" aria-label="{esc(spec.get("title","Architecture diagram"))}">',
           '<defs><marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" class="ah"/></marker></defs>']
    for name, x, y, w, h in boxes:
        out.append(f'<rect class="grp" x="{x}" y="{y}" width="{w}" height="{h}" rx="14"/>'
                   f'<text class="gt" x="{x + 16}" y="{y + 22}">{esc(name).upper()}</text>')
    labels = []
    for d, (lx, ly), text in routed:
        out.append(f'<path class="edge" d="{d}" marker-end="url(#arr)"/>')
        if text: labels.append((lx, ly, text))
    for nid, (x, y, node) in pos.items():
        href = icon_href(node.get("icon"))
        mono = esc((node["label"][:2]).upper())
        out.append(f'<g><rect class="node" x="{x}" y="{y}" width="{NODE_W}" height="{NODE_H}" rx="10"/>'
                   f'<rect class="tile" x="{x + 12}" y="{y + 14}" width="36" height="36" rx="8"/>'
                   f'<text class="mono" x="{x + 30}" y="{y + 37}" text-anchor="middle"{' style="display:none"' if href else ''}>{mono}</text>')
        if href:
            out.append(f'<image href="{esc(href)}" x="{x + 18}" y="{y + 20}" width="24" height="24" '
                       'onerror="this.previousElementSibling.style.display=\'inline\';this.remove()"/>')
        out.append(f'<text class="nl" x="{x + 60}" y="{y + 29}">{esc(node["label"])}</text>')
        if node.get("sub"):
            out.append(f'<text class="ns" x="{x + 60}" y="{y + 47}">{esc(node["sub"])}</text>')
        out.append('</g>')
    for lx, ly, text in labels:  # drawn last, with a background pill, so lines never cover labels
        w = 7 * len(text) + 14
        out.append(f'<rect class="pill" x="{lx - w / 2}" y="{ly - 10}" width="{w}" height="20" rx="10"/>'
                   f'<text class="el" x="{lx}" y="{ly + 4}" text-anchor="middle">{esc(text)}</text>')
    out.append('</svg>')
    svg = "\n".join(out)
    scheme = {"light": "light", "dark": "dark"}.get(theme, "light dark")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(spec.get('title','Stack diagram'))}</title>
<style>
:root{{color-scheme:{scheme};--bg:#f7f7f5;--fg:#1d1f24;--muted:#6b6f78;--grp:#ffffff;--grpb:#e3e3de;--node:#ffffff;--nodeb:#d9d9d3;--edge:#8a8f99;--pill:#f7f7f5}}
@media (prefers-color-scheme:dark){{:root:not([data-theme=light]){{--bg:#15171b;--fg:#ecedef;--muted:#9a9ea7;--grp:#1c1f24;--grpb:#2b2f36;--node:#22262c;--nodeb:#343941;--edge:#7d838d;--pill:#15171b}}}}
:root[data-theme=dark]{{--bg:#15171b;--fg:#ecedef;--muted:#9a9ea7;--grp:#1c1f24;--grpb:#2b2f36;--node:#22262c;--nodeb:#343941;--edge:#7d838d;--pill:#15171b}}
body{{margin:0;padding:24px 16px;background:var(--bg);color:var(--fg);font:15px/1.4 ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}}
h1{{font-size:18px;font-weight:600;margin:0 0 16px}} .wrap{{overflow-x:auto}} svg{{min-width:640px;width:100%;height:auto}}
.grp{{fill:var(--grp);stroke:var(--grpb)}} .gt{{fill:var(--muted);font-size:11px;letter-spacing:.08em;font-weight:600}}
.node{{fill:var(--node);stroke:var(--nodeb)}} .tile{{fill:#fff;stroke:#e6e6e1}} .mono{{fill:#555;font-size:12px;font-weight:700}}
.nl{{fill:var(--fg);font-size:14px;font-weight:600}} .ns{{fill:var(--muted);font-size:12px}}
.edge{{fill:none;stroke:var(--edge);stroke-width:1.5}} .ah{{fill:var(--edge)}}
.pill{{fill:var(--pill);stroke:var(--grpb)}} .el{{fill:var(--muted);font-size:11px}}
</style></head><body{' data-theme="'+theme+'"' if theme in ('light','dark') else ''}>
<h1>{esc(spec.get('title',''))}</h1><div class="wrap">{svg}</div></body></html>"""

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("spec"); ap.add_argument("-o", "--out", default="stack.html")
    ap.add_argument("--theme", default="auto", choices=["auto", "light", "dark"])
    ap.add_argument("--direction", choices=["LR", "TB"])
    a = ap.parse_args()
    spec = json.loads(pathlib.Path(a.spec).read_text())
    ids = [n["id"] for g in spec["groups"] for n in g["nodes"]]
    if len(ids) != len(set(ids)): sys.exit("duplicate node ids in spec")
    direction = a.direction or spec.get("direction", "LR")
    pathlib.Path(a.out).write_text(render(spec, a.theme, direction))
    print(f"wrote {a.out} ({len(ids)} nodes, {len(spec.get('edges', []))} edges)")

if __name__ == "__main__":
    main()
