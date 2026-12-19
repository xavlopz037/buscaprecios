"""Buscador de precios de supermercados (Ofertas del Valle).

Lee productos.csv, busca cada producto en las tiendas online, elige el que
coincide (marca + tamaño) y genera:
  docs/index.html    la página (a partir de plantilla.html)
  docs/datos.json    los mismos datos en crudo
  docs/historial.csv un renglón por producto, súper y día
"""
import csv, datetime, html, json, os, re, subprocess, sys, time, unicodedata, urllib.parse, urllib.request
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
COTO = [  # Coto Digital cambió de dirección varias veces: se prueban las dos
    "https://www.cotodigital.com.ar/sitios/cdigi/categoria?Dy=1&Nrpp=48&Ntt={q}&format=json",
    "https://www.cotodigital3.com.ar/sitios/cdigi/browse?Dy=1&Nrpp=48&Ntt={q}&format=json",
]
TIENDAS = ["La Anónima", "Coto"] + list(VTEX)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36",
      "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.9,*/*;q=0.8",
      "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
      "Sec-Ch-Ua": '"Chromium";v="131", "Not_A Brand";v="24", "Google Chrome";v="131"',
      "Sec-Ch-Ua-Mobile": "?0", "Sec-Ch-Ua-Platform": '"Windows"',
      "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Site": "same-origin",
      "Upgrade-Insecure-Requests": "1"}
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
    page = get(LA_ANONIMA.format(q=urllib.parse.quote(palabras)),
               {"Cookie": LA_ANONIMA_COOKIES, "Referer": "https://www.laanonima.com.ar/"})
    out, vistos = [], set()
    for href, nombre, precio, antes in RE_LA.findall(page):
        if href not in vistos:
            vistos.add(href)
            out.append({"n": html.unescape(nombre), "p": float(precio), "l": max(float(precio), float(antes)),
                        "u": "https://www.laanonima.com.ar" + href})
    return out


def _registros_coto(nodo):
    """Recorre el JSON de Coto (Endeca) buscando los productos, estén donde estén."""
    if isinstance(nodo, dict):
        at = nodo.get("attributes")
        if isinstance(at, dict) and "product.displayName" in at:
            yield nodo
        else:
            for v in nodo.values():
                yield from _registros_coto(v)
    elif isinstance(nodo, list):
        for v in nodo:
            yield from _registros_coto(v)


def _primero(at, *claves):
    for k in claves:
        v = at.get(k)
        if isinstance(v, list):
            v = v[0] if v else None
        if v not in (None, ""):
            return v
    return None


def buscar_coto(q):
    ultimo = None
    for plantilla in COTO:
        try:
            texto = get(plantilla.format(q=urllib.parse.quote(q)), {"Accept": "application/json"})
            datos = json.loads(texto)
        except Exception as e:
            ultimo = e
            continue
        out, vistos = [], set()
        for rec in _registros_coto(datos):
            at = rec["attributes"]
            nombre = _primero(at, "product.displayName", "sku.displayName")
            precio = _primero(at, "sku.activePrice", "product.activePrice", "sku.precioLista")
            lista = _primero(at, "sku.referencePrice", "sku.precioLista") or precio
            if not nombre or not precio or nombre in vistos:
                continue
            vistos.add(nombre)
            link = (rec.get("detailsAction") or {}).get("recordState") or ""
            base = plantilla.split("/sitios/")[0]
            out.append({"n": str(nombre), "p": float(precio), "l": max(float(precio), float(lista)),
                        "u": base + "/sitios/cdigi/productos" + link.split("?")[0] if link else
                             base + "/sitios/cdigi/categoria?Ntt=" + urllib.parse.quote(q)})
        return out
    raise RuntimeError(f"Coto no respondió ({ultimo})")


def buscar(tienda, q):
    if tienda == "La Anónima":
        return buscar_la_anonima(q)
    if tienda == "Coto":
        return buscar_coto(q)
    return buscar_vtex(VTEX[tienda], q)


def recorrer_tienda(tienda, filas):
    """Busca todos los productos en una tienda. Devuelve ({producto: resultado}, [errores])."""
    cache, res, errores = {}, {}, []
    for f in filas:
        q = f["busqueda"]
        if q not in cache:
            try:
                cache[q] = buscar(tienda, q)
            except Exception as e:
                cache[q] = None
                errores.append(f"{tienda} / {q}: {e}")
                # si la tienda bloquea las primeras 6 búsquedas seguidas, no insistimos
                if len(errores) >= 6 and all(v is None for v in cache.values()):
                    errores.append(f"{tienda}: bloqueó todas las búsquedas, se usa el último precio conocido")
                    break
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
def ultimos_conocidos(path, hoy):
    """Último precio guardado de cada producto/súper (para cuando una tienda bloquea)."""
    ult = {}
    if not os.path.exists(path):
        return ult
    for r in csv.DictReader(open(path, encoding="utf-8")):
        if r["fecha"] < hoy:
            k = (r["producto"], r["super"])
            if k not in ult or r["fecha"] >= ult[k]["fecha"]:
                ult[k] = r
    return ult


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
    errores = []
    for t, _, es in resultados:
        errores += es if len(es) <= 5 else es[:2] + [f"{t}: {len(es)} búsquedas con error en total"]

    os.makedirs("docs", exist_ok=True)
    hist = "docs/historial.csv"
    antes = precios_anteriores(hist, hoy)
    ult = ultimos_conocidos(hist, hoy)
    viejos = {t for t in TIENDAS if not por_tienda[t]}  # tiendas que hoy no dieron nada
    productos = []
    for f in filas:
        precios = {}
        for t in TIENDAS:
            r = por_tienda[t].get(f["producto"])
            if not r and t in viejos and (f["producto"], t) in ult:
                u = ult[(f["producto"], t)]
                r = {"p": float(u["precio"]), "l": float(u["precio_lista"]), "n": u["nombre_en_web"],
                     "u": u.get("link") or "", "f": u["fecha"]}
            if r:
                if (f["producto"], t) in antes:
                    r["a"] = antes[(f["producto"], t)]
                precios[t] = r
        productos.append({"c": f["categoria"], "n": f["producto"], "t": f.get("tamano", ""), "s": precios})

    # historial: se reemplaza el día de hoy si se corre dos veces
    viejas = []
    if os.path.exists(hist):
        viejas = [r for r in csv.reader(open(hist, encoding="utf-8"))][1:]
        viejas = [r for r in viejas if r and r[0] != hoy]
    with open(hist, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["fecha", "producto", "super", "precio", "precio_lista", "nombre_en_web", "link"])
        w.writerows(r + [""] * (7 - len(r)) for r in viejas)
        for p in productos:
            for t, r in p["s"].items():
                if "f" not in r:  # los precios viejos no se vuelven a guardar
                    w.writerow([hoy, p["n"], t, r["p"], r["l"], r["n"], r["u"]])

    promos = []
    if os.path.exists("promos.csv"):
        for r in csv.DictReader(open("promos.csv", encoding="utf-8")):
            if (not r.get("desde") or r["desde"] <= hoy) and (not r.get("hasta") or hoy <= r["hasta"]):
                promos.append(r)
    datos = {"fecha": hoy, "hora": ahora.strftime("%H:%M"), "tiendas": TIENDAS,
             "productos": productos, "promos": promos, "errores": errores[:50]}
    json.dump(datos, open("docs/datos.json", "w", encoding="utf-8"), ensure_ascii=False)
    plantilla = open("plantilla.html", encoding="utf-8").read()
    js = json.dumps(datos, ensure_ascii=False).replace("</", "<\\/")
    open("docs/index.html", "w", encoding="utf-8").write(plantilla.replace("/*DATOS*/null", js))

    encontrados = sum(len(p["s"]) for p in productos)
    print(f"Listo: {len(productos)} productos, {encontrados} precios encontrados, {len(errores)} errores")
    if errores:
        print("Primeros errores:", *errores[:5], sep="\n  ")
    hacer_imagenes()


def hacer_imagenes():
    """Imágenes para Instagram. En GitHub instala lo necesario solo; en la compu, si ya está instalado."""
    try:
        if os.environ.get("GITHUB_ACTIONS"):
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "playwright"], check=True)
            subprocess.run([sys.executable, "-m", "playwright", "install", "--with-deps", "chromium"], check=True,
                           stdout=subprocess.DEVNULL)
        import imagenes
        imagenes.main()
    except Exception as e:
        print("No se generaron las imágenes de Instagram:", e)


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    sys.stdout.reconfigure(encoding="utf-8")
    main()
