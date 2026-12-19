"""Genera las imágenes del día para Instagram a partir de docs/datos.json.

Crea en docs/ig/:
  historia-ahorros.png  1080x1920  top 5 ahorros
  post-ahorros.png      1080x1350  top 4 ahorros (para el feed)
  post-ranking.png      1080x1350  qué súper está más barato
  historia-promos.png   1080x1920  promos bancarias de hoy (si hay)
Necesita: pip install playwright && python -m playwright install chromium
"""
import datetime, html, json, os, sys
from playwright.sync_api import sync_playwright

COL = {"La Anónima": "#2a5bd7", "Coto": "#c2410c", "Carrefour": "#0ea5e9", "ChangoMás": "#16a34a",
       "Jumbo": "#84cc16", "Vea": "#dc2626", "Disco": "#db2777"}
DIAS = ["lun", "mar", "mie", "jue", "vie", "sab", "dom"]
NOMBRE_DIA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]
CUENTA = "Ofertas del Valle"   # cambialo cuando tengas el nombre de la cuenta
PIE = "Todos los precios: link en la bio"

e = html.escape


def money(v):
    return "$" + f"{round(v):,}".replace(",", ".")


CSS = """
@import url('https://fonts.googleapis.com/css2?family=Anton&family=Fira+Sans:wght@500;600;700;800&display=swap');
*{box-sizing:border-box;margin:0}
body{width:W;height:H;background:#ffd23f;font-family:'Fira Sans',sans-serif;color:#0b2a5c;overflow:hidden;position:relative}
.top{background:#0b2a5c;color:#ffd23f;padding:56px 64px 44px;position:relative;overflow:hidden}
.top:after{content:"";position:absolute;right:-90px;top:-90px;width:360px;height:360px;border-radius:50%;background:#ffd23f;opacity:.13}
.brand{font:600 30px 'Fira Sans';color:#fff;opacity:.9;letter-spacing:1px;text-transform:uppercase}
h1{font:400 TITLEpx Anton;line-height:.95;text-transform:uppercase;margin-top:12px}
.date{font:600 32px 'Fira Sans';color:#fff;margin-top:14px}
.body{padding:40px 56px;display:flex;flex-direction:column;gap:GAPpx}
.card{background:#fff;border-radius:30px;padding:28px 34px;display:grid;grid-template-columns:1fr auto;gap:6px 20px;align-items:center;box-shadow:0 6px 0 rgba(11,42,92,.12)}
.pn{font:800 38px 'Fira Sans';line-height:1.1}
.pct{grid-row:span 3;font:400 92px Anton;color:#e63946;line-height:1;text-align:right}
.pct small{display:block;font:700 22px 'Fira Sans';color:#0b2a5c;text-align:right}
.best{font:700 34px 'Fira Sans';color:#0b7a3b}.best b{font-size:46px}
.vs{font:600 26px 'Fira Sans';color:#6b7385}
.dot{display:inline-block;width:20px;height:20px;border-radius:50%;margin-right:8px;vertical-align:1px}
.foot{position:absolute;left:0;right:0;bottom:0;background:#0b2a5c;color:#fff;font:700 32px 'Fira Sans';padding:34px 56px;display:flex;justify-content:space-between}
.foot span{color:#ffd23f}
.rk{background:#fff;border-radius:26px;padding:22px 30px;display:grid;grid-template-columns:60px 230px 1fr 170px;align-items:center;gap:18px;font:800 36px 'Fira Sans'}
.rk .n{font:400 54px Anton;color:#6b7385}.rk:first-child .n{color:#12a150}
.bar{height:30px;border-radius:15px;background:#f0ece0;overflow:hidden}.bar i{display:block;height:100%;border-radius:15px}
.rk .v{text-align:right;font-size:34px}.rk .v small{display:block;font:600 20px 'Fira Sans';color:#6b7385}
.note{font:600 26px 'Fira Sans';color:#0b2a5c;opacity:.8}
.pm{background:#fff;border-radius:30px;padding:30px 36px;display:grid;grid-template-columns:auto 1fr;gap:4px 28px;align-items:center}
.pm .pc{font:400 110px Anton;color:#e63946;grid-row:span 3;line-height:1}
.pm .ps{font:800 46px 'Fira Sans'}.pm .pd{font:600 32px 'Fira Sans'}.pm .pt{font:600 26px 'Fira Sans';color:#6b7385}
"""


def pagina(w, h, titulo, size, gap, cuerpo, fecha_txt, zoom=1.0):
    css = CSS.replace("W", f"{w}px").replace("H", f"{h}px").replace("TITLE", str(size)).replace("GAP", str(gap))
    css += f".body{{zoom:{zoom}}}"
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{css}</style></head><body>
<div class="top"><div class="brand">{e(CUENTA)}</div><h1>{titulo}</h1><div class="date">{e(fecha_txt)}</div></div>
<div class="body">{cuerpo}</div>
<div class="foot">{e(PIE)}<span>Precios online</span></div></body></html>"""


def ahorros(productos, n):
    out = []
    for p in productos:
        v = sorted(((t, r["p"]) for t, r in p["s"].items() if "f" not in r), key=lambda x: x[1])
        if len(v) >= 3:
            gap = (v[-1][1] - v[0][1]) / v[-1][1]
            if 0.08 <= gap < 0.7:
                out.append((gap, p["n"], v[0], v[-1]))
    out.sort(reverse=True)
    return out[:n]


def tarjetas(items):
    return "".join(f"""<div class="card"><div class="pn">{e(nombre)}</div>
<div class="pct">-{round(g * 100)}%<small>de diferencia</small></div>
<div class="best"><span class="dot" style="background:{COL.get(b[0], '#999')}"></span>{e(b[0])} <b>{money(b[1])}</b></div>
<div class="vs">vs {money(m[1])} en {e(m[0])}</div></div>""" for g, nombre, b, m in items)


def ranking(productos, tiendas):
    acc = {t: [0.0, 0, 0] for t in tiendas}
    for p in productos:
        v = {t: r["p"] for t, r in p["s"].items() if "f" not in r}
        if len(v) >= 3:
            mn = min(v.values())
            for t, x in v.items():
                acc[t][0] += x / mn - 1
                acc[t][1] += 1
                acc[t][2] += x == mn
    rows = sorted(((s / n, t, w) for t, (s, n, w) in acc.items() if n >= 5))
    if not rows:
        return ""
    mx = max(r[0] for r in rows) or 0.01
    return "".join(f"""<div class="rk"><span class="n">{i + 1}</span><span>{e(t)}</span>
<div class="bar"><i style="width:{max(4, v / mx * 100):.0f}%;background:{COL.get(t, '#999')}"></i></div>
<span class="v">+{v * 100:.1f}%<small>{w} más barato</small></span></div>""" for i, (v, t, w) in enumerate(rows))


def main():
    d = json.load(open("docs/datos.json", encoding="utf-8"))
    f = datetime.date.fromisoformat(d["fecha"])
    fecha_txt = f"{NOMBRE_DIA[f.weekday()].capitalize()} {f.day} de {MESES[f.month - 1]}"
    os.makedirs("docs/ig", exist_ok=True)
    piezas = {}

    top5 = ahorros(d["productos"], 5)
    if top5:
        piezas["historia-ahorros.png"] = (1080, 1920, pagina(1080, 1920, "Dónde conviene<br>comprar hoy", 118, 26, tarjetas(top5), fecha_txt, 1.08))
        piezas["post-ahorros.png"] = (1080, 1350, pagina(1080, 1350, "Ahorros de hoy", 96, 18, tarjetas(top5[:4]), fecha_txt))
    rk = ranking(d["productos"], d["tiendas"])
    if rk:
        piezas["post-ranking.png"] = (1080, 1350, pagina(1080, 1350, "¿Quién está más<br>barato hoy?", 92, 16,
            rk + '<div class="note">Cuánto más caro está cada súper, en promedio, que el más barato de cada producto.</div>', fecha_txt))
    hoy = DIAS[f.weekday()]
    promos = [p for p in d.get("promos", []) if p["dias"] == "todos" or hoy in p["dias"].split("|")]
    if promos:
        cuerpo = "".join(f"""<div class="pm"><span class="pc">{e(p['descuento'])}</span><span class="ps">{e(p['super'])}</span>
<span class="pd">{e(p['medio'])}</span><span class="pt">Tope {e(p['tope'])}</span></div>""" for p in promos[:5])
        piezas["historia-promos.png"] = (1080, 1920, pagina(1080, 1920, "Promos de hoy<br>en el súper", 118, 26, cuerpo, fecha_txt, 1.25))

    for viejo in os.listdir("docs/ig"):
        if viejo.endswith(".png") and viejo not in piezas:
            os.remove(os.path.join("docs/ig", viejo))
    with sync_playwright() as pw:
        nav = pw.chromium.launch()
        for nombre, (w, h, doc) in piezas.items():
            pg = nav.new_page(viewport={"width": w, "height": h})
            pg.set_content(doc, wait_until="networkidle")
            pg.wait_for_timeout(300)
            pg.screenshot(path=f"docs/ig/{nombre}")
            pg.close()
            print("  imagen:", nombre)
        nav.close()


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    sys.stdout.reconfigure(encoding="utf-8")
    main()
