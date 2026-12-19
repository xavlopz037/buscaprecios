"""Buscador de precios de supermercados (Ofertas del Valle).

Lee productos.csv, busca cada producto en las tiendas online, elige el que
coincide (marca + tamaño) y genera:
  docs/index.html    la página (a partir de plantilla.html)
  docs/datos.json    los mismos datos en crudo
  docs/historial.csv un renglón por producto, súper y día
"""
import csv, datetime, html, json, os, re, sys, time, unicodedata, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

VTEX = {
    "Carrefour": "https://www.carrefour.com.ar",
    "ChangoMás": "https://www.masonline.com.ar",
    "Jumbo": "https://www.jumbo.com.ar",
    "Vea": "https://www.vea.com.ar",
    "Disco": "https://www.disco.com.ar",
}
LA_ANONIMA = "https://www.laanonima.com.ar/buscar/{q}"
# Sucursal y zona de precios de Neuquén capital
LA_ANONIMA_COOKIES = ("Id-Sucursal-Super=8; idZonaPrecio=8; codigoPostal=8300; ciudad_id=1568; "
                      "provincia_id=16; ciudad=Neuqu%C3%A9n; provincia=Neuqu%C3%A9n; tipoEnvioUnificado=3")
TIENDAS = ["La Anónima"] + list(VTEX)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
      "Accept": "application/json,text/html;q=0.9"}
PAUSA = 0.5  # segundos entre búsquedas en una misma tienda


# ---------- coincidencias ----------
def norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"(\d),(\d)", r"\1.\2", s)
    s = re.sub(r"['’`´]", "", s)
    s = re.sub(r"([a-z])(\d)", r"\1 \2", s)
    return re.sub(r"\s+", " ", s)


def has(n, word):
    w = re.escape(norm(word).strip())
    return re.search(r"(^|[^a-z0-9])" + w + r"(s|es)?($|[^a-z0-9])", n) is not None


UNID = {"kg": ("g", 1000), "kilo": ("g", 1000), "kilos": ("g", 1000), "g": ("g", 1), "gr": ("g", 1),
        "grs": ("g", 1), "gramos": ("g", 1), "grm": ("g", 1), "ml": ("ml", 1), "cc": ("ml", 1),
        "cm3": ("ml", 1), "l": ("ml", 1000), "lt": ("ml", 1000), "lts": ("ml", 1000), "ltr": ("ml", 1000),
        "litro": ("ml", 1000), "litros": ("ml", 1000), "un": ("u", 1), "u": ("u", 1), "uni": ("u", 1),
        "unid": ("u", 1), "unidades": ("u", 1), "sobres": ("u", 1), "cubos": ("u", 1),
        "saquitos": ("u", 1), "rollos": ("u", 1)}
RE_TAM = re.compile(r"(\d+(?:\.\d+)?)\s*(kilos|kilo|kg|gramos|grs|grm|gr|g|ml|cc|cm3|litros|litro|ltr|lts|lt|l|"
                    r"unidades|unid|uni|un|u|sobres|saquitos|rollos|cubos)(?![a-z])")
RE_X = re.compile(r"(?:^|\s)x\s*(\d+)(?![\d.]*\s*(?:kg|g|gr|grs|ml|cc|l|lt|lts|m|mts|metros))")


def tamanos(n):
    out = [(UNID[u][0], float(v) * UNID[u][1]) for v, u in RE_TAM.findall(n)]
    out += [("u", float(v)) for v in RE_X.findall(n)]
    return out


def objetivo(t):
    m = re.fullmatch(r"([\d.]+)(kg|g|ml|u)", (t or "").strip())
    return (UNID[m[2]][0], float(m[1]) * UNID[m[2]][1]) if m else None


def coincide(nombre, fila):
    n = norm(nombre)
    for grupo in filter(None, fila["debe_incluir"].split(";")):
        if not any(has(n, alt) for alt in grupo.split("|")):
            return False
    if any(has(n, x) for x in filter(None, (fila.get("excluir") or "").split("|"))):
        return False
    t = objetivo(fila.get("tamano"))
    if t and not any(b == t[0] and abs(v - t[1]) <= t[1] * 0.03 for b, v in tamanos(n)):
        return False
    return True


# ---------- tiendas ----------
def get(url, headers=None):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    for intento in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except Exception:
            if intento == 2:
                raise
            time.sleep(2 + intento * 3)


def buscar_vtex(base, q):
    url = f"{base}/api/catalog_system/pub/products/search?ft={urllib.parse.quote(q)}&_from=0&_to=29"
    out = []
    for p in json.loads(get(url)):
        for it in p.get("items", []):
            for s in it.get("sellers", [])[:1]:
                o = s.get("commertialOffer", {})
                if o.get("Price") and o.get("AvailableQuantity", 0) > 0:
                    out.append({"n": p.get("productName", ""), "p": float(o["Price"]),
                                "l": float(o.get("ListPrice") or o["Price"]), "u": p.get("link", base)})
    return out


RE_LA = re.compile(r'<a href="([^"]+)"[^>]*?data-nombre\s*=\s*"([^"]*)"[\s\S]*?'
                   r'data-precio\s*=\s*"([\d.]+)"\s*data-precio_anterior\s*=\s*"([\d.]+)"')


def buscar_la_anonima(q):
    palabras = " ".join(w for w in q.split() if not re.search(r"\d", w))  # su buscador no acepta números
    page = get(LA_ANONIMA.format(q=urllib.parse.quote(palabras)), {"Cookie": LA_ANONIMA_COOKIES})
    out, vistos = [], set()
    for href, nombre, precio, antes in RE_LA.findall(page):
        if href not in vistos:
            vistos.add(href)
            out.append({"n": html.unescape(nombre), "p": float(precio), "l": max(float(precio), float(antes)),
                        "u": "https://www.laanonima.com.ar" + href})
    return out


def recorrer_tienda(tienda, filas):
    """Busca todos los productos en una tienda. Devuelve ({producto: resultado}, [errores])."""
    cache, res, errores = {}, {}, []
    for f in filas:
        q = f["busqueda"]
        if q not in cache:
            try:
                cache[q] = buscar_la_anonima(q) if tienda == "La Anónima" else buscar_vtex(VTEX[tienda], q)
            except Exception as e:
                cache[q] = None
                errores.append(f"{tienda} / {q}: {e}")
            time.sleep(PAUSA)
        ok = [r for r in (cache[q] or []) if coincide(r["n"], f)]
        if ok:
            r = min(ok, key=lambda r: r["p"])
            # Jumbo/Vea/Disco publican un "precio de lista" inflado: solo cuenta si es creíble
            lista = r["l"] if r["p"] * 1.01 < r["l"] <= r["p"] * 2.5 else r["p"]
            res[f["producto"]] = {"p": round(r["p"], 2), "l": round(lista, 2), "n": r["n"], "u": r["u"]}
    print(f"  {tienda}: {len(res)}/{len(filas)} productos, {len(errores)} errores", flush=True)
    return tienda, res, errores


# ---------- historial ----------
def precios_anteriores(path, hoy):
    """Último precio de cada producto/súper antes de hoy."""
    prev = {}
    if not os.path.exists(path):
        return prev
    for r in csv.DictReader(open(path, encoding="utf-8")):
        if r["fecha"] < hoy:
            k = (r["producto"], r["super"])
            if k not in prev or r["fecha"] >= prev[k][0]:
                prev[k] = (r["fecha"], float(r["precio"]))
    return {k: v[1] for k, v in prev.items()}


def main():
    ahora = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-3)))
    hoy = ahora.date().isoformat()
    filas = list(csv.DictReader(open("productos.csv", encoding="utf-8")))
    print(f"Buscando {len(filas)} productos en {len(TIENDAS)} supermercados...", flush=True)

    with ThreadPoolExecutor(len(TIENDAS)) as ex:
        resultados = list(ex.map(lambda t: recorrer_tienda(t, filas), TIENDAS))
    por_tienda = {t: r for t, r, _ in resultados}
    errores = [e for _, _, es in resultados for e in es]

    os.makedirs("docs", exist_ok=True)
    hist = "docs/historial.csv"
    antes = precios_anteriores(hist, hoy)
    productos = []
    for f in filas:
        precios = {}
        for t in TIENDAS:
            r = por_tienda[t].get(f["producto"])
            if r:
                if (f["producto"], t) in antes:
                    r["a"] = antes[(f["producto"], t)]
                precios[t] = r
        productos.append({"c": f["categoria"], "n": f["producto"], "s": precios})

    # historial: se reemplaza el día de hoy si se corre dos veces
    viejas = []
    if os.path.exists(hist):
        viejas = [r for r in csv.reader(open(hist, encoding="utf-8"))][1:]
        viejas = [r for r in viejas if r and r[0] != hoy]
    with open(hist, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["fecha", "producto", "super", "precio", "precio_lista", "nombre_en_web"])
        w.writerows(viejas)
        for p in productos:
            for t, r in p["s"].items():
                w.writerow([hoy, p["n"], t, r["p"], r["l"], r["n"]])

    datos = {"fecha": hoy, "hora": ahora.strftime("%H:%M"), "tiendas": TIENDAS,
             "productos": productos, "errores": errores[:50]}
    json.dump(datos, open("docs/datos.json", "w", encoding="utf-8"), ensure_ascii=False)
    plantilla = open("plantilla.html", encoding="utf-8").read()
    js = json.dumps(datos, ensure_ascii=False).replace("</", "<\\/")
    open("docs/index.html", "w", encoding="utf-8").write(plantilla.replace("/*DATOS*/null", js))

    encontrados = sum(len(p["s"]) for p in productos)
    print(f"Listo: {len(productos)} productos, {encontrados} precios encontrados, {len(errores)} errores")
    if errores:
        print("Primeros errores:", *errores[:5], sep="\n  ")


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    sys.stdout.reconfigure(encoding="utf-8")
    main()
