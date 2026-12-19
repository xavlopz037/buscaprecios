"""Buscador de precios de supermercados (Ofertas del Valle).

Consulta las tiendas online, elige el producto que coincide con cada fila de
productos.csv, y genera docs/index.html (tabla) y docs/historial.csv.
"""
import csv, datetime, html, json, os, re, time, unicodedata, urllib.parse, urllib.request

# Tiendas con la plataforma VTEX: todas responden igual.
VTEX = {
    "Carrefour": "https://www.carrefour.com.ar",
    "ChangoMás": "https://www.masonline.com.ar",
    "Jumbo": "https://www.jumbo.com.ar",
    "Vea": "https://www.vea.com.ar",
    "Disco": "https://www.disco.com.ar",
}
LA_ANONIMA = "https://www.laanonima.com.ar/buscar/{q}"
# Sucursal y zona de precios de Neuquén capital (sin esto La Anónima muestra precios de otra zona)
LA_ANONIMA_COOKIES = ("Id-Sucursal-Super=8; idZonaPrecio=8; codigoPostal=8300; ciudad_id=1568; "
                      "provincia_id=16; ciudad=Neuqu%C3%A9n; provincia=Neuqu%C3%A9n; tipoEnvioUnificado=3")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
      "Accept": "application/json,text/html;q=0.9"}


def norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s.replace(",", "."))


def matches(name, must, exclude):
    n = norm(name)
    for group in filter(None, must.split(";")):
        if not any(norm(alt) in n for alt in group.split("|")):
            return False
    return not any(norm(x) in n for x in filter(None, exclude.split("|")))


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", "replace")


def search_vtex(base, query):
    url = f"{base}/api/catalog_system/pub/products/search?ft={urllib.parse.quote(query)}&_from=0&_to=19"
    out = []
    for p in json.loads(get(url)):
        for it in p.get("items", []):
            for s in it.get("sellers", [])[:1]:
                o = s.get("commertialOffer", {})
                if o.get("Price") and o.get("AvailableQuantity", 0) > 0:
                    out.append({"name": p.get("productName", ""), "price": float(o["Price"]),
                                "list": float(o.get("ListPrice") or o["Price"]), "link": p.get("link", base)})
    return out


def search_la_anonima(query):
    """El buscador de La Anónima no acepta números: busca solo con las palabras."""
    words = " ".join(w for w in query.split() if not re.search(r"\d", w))
    url = LA_ANONIMA.format(q=urllib.parse.quote(words))
    req = urllib.request.Request(url, headers={**UA, "Cookie": LA_ANONIMA_COOKIES})
    with urllib.request.urlopen(req, timeout=25) as r:
        page = r.read().decode("utf-8", "replace")
    out, seen = [], set()
    pat = re.compile(r'<a href="([^"]+)"[^>]*?data-nombre\s*=\s*"([^"]*)"[\s\S]*?'
                     r'data-precio\s*=\s*"([\d.]+)"\s*data-precio_anterior\s*=\s*"([\d.]+)"')
    for href, name, price, before in pat.findall(page):
        if href in seen:
            continue
        seen.add(href)
        out.append({"name": html.unescape(name), "price": float(price), "list": max(float(price), float(before)),
                    "link": "https://www.laanonima.com.ar" + href})
    return out


def best(results, must, exclude):
    ok = [r for r in results if matches(r["name"], must, exclude)]
    return min(ok, key=lambda r: r["price"]) if ok else None


def money(v):
    return "$" + f"{v:,.0f}".replace(",", ".")


def main():
    today = datetime.date.today().isoformat()
    rows = list(csv.DictReader(open("productos.csv", encoding="utf-8")))
    stores = list(VTEX) + ["La Anónima"]
    table, errors = [], []
    for row in rows:
        found = {}
        for st in stores:
            try:
                res = search_la_anonima(row["busqueda"]) if st == "La Anónima" else search_vtex(VTEX[st], row["busqueda"])
                b = best(res, row["debe_incluir"], row.get("excluir", ""))
                if b:
                    found[st] = b
            except Exception as e:  # una tienda caída no frena el resto
                errors.append(f"{st} / {row['producto']}: {e}")
            time.sleep(0.6)
        table.append((row["producto"], found))
        print(row["producto"], {k: v["price"] for k, v in found.items()})

    os.makedirs("docs", exist_ok=True)
    hist = "docs/historial.csv"
    new = not os.path.exists(hist)
    with open(hist, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["fecha", "producto", "super", "precio", "precio_lista", "nombre_en_web"])
        for prod, found in table:
            for st, r in found.items():
                w.writerow([today, prod, st, r["price"], r["list"], r["name"]])

    # oferta de la semana: la mayor diferencia entre el más barato y el más caro
    gaps = []
    for prod, found in table:
        if len(found) >= 2:
            lo, hi = min(found.items(), key=lambda kv: kv[1]["price"]), max(found.items(), key=lambda kv: kv[1]["price"])
            gaps.append(((hi[1]["price"] - lo[1]["price"]) / hi[1]["price"], prod, lo, hi))
    gaps.sort(reverse=True)

    e = html.escape
    head = "".join(f"<th>{e(s)}</th>" for s in stores)
    body = []
    for prod, found in table:
        lo = min((r["price"] for r in found.values()), default=None)
        cells = []
        for st in stores:
            r = found.get(st)
            if not r:
                cells.append("<td class=na>—</td>")
            else:
                cls = "min" if r["price"] == lo else ""
                promo = " <small>oferta</small>" if r["list"] > r["price"] * 1.01 else ""
                cells.append(f'<td class="{cls}"><a href="{e(r["link"])}" title="{e(r["name"])}">{money(r["price"])}</a>{promo}</td>')
        body.append(f"<tr><th>{e(prod)}</th>{''.join(cells)}</tr>")
    top = "".join(f"<li><b>{e(p)}</b>: {e(lo[0])} {money(lo[1]['price'])} contra {e(hi[0])} {money(hi[1]['price'])} "
                  f"(te ahorrás {round(g*100)}%)</li>" for g, p, lo, hi in gaps[:5])
    page = f"""<!doctype html><html lang=es><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Precios del día</title><style>
body{{font:16px/1.45 system-ui,sans-serif;margin:0;background:#ffd23f;color:#0b2a5c}}
header{{background:#0b2a5c;color:#ffd23f;padding:18px 16px}}h1{{margin:0;font-size:28px}}
main{{padding:16px;max-width:1100px;margin:auto}}.box{{background:#fff;border-radius:16px;padding:14px 18px;margin-bottom:16px}}
.scroll{{overflow-x:auto;background:#fff;border-radius:16px}}table{{border-collapse:collapse;width:100%;font-size:15px}}
th,td{{padding:8px 10px;border-bottom:1px solid #eee;text-align:right;white-space:nowrap}}tbody th{{text-align:left}}
td.min{{background:#d8f5e3;font-weight:700}}td.na{{color:#aaa}}a{{color:inherit}}small{{color:#e63946;font-weight:700}}
</style></head><body><header><h1>Precios del día · {today}</h1>Precios de las tiendas online. En verde, el más barato.</header><main>
<div class=box><b>Mayores diferencias de hoy</b> (ideas para la "oferta de la semana"):<ul>{top or "<li>Sin datos suficientes</li>"}</ul></div>
<div class=scroll><table><thead><tr><th>Producto</th>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>
<p>Los precios online pueden no coincidir con los de las sucursales del Valle. Tocá un precio para ver el producto exacto.</p>
{"<details><summary>Errores de esta corrida</summary><pre>" + e(chr(10).join(errors)) + "</pre></details>" if errors else ""}
</main></body></html>"""
    open("docs/index.html", "w", encoding="utf-8").write(page)
    print(f"Listo: {len(table)} productos, {len(errors)} errores")


if __name__ == "__main__":
    main()
