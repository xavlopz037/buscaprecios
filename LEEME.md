# Buscaprecios · Ofertas del Valle

Todos los días a las 8 de la mañana busca 107 productos de marca en La Anónima (sucursal Neuquén),
Carrefour, ChangoMás, Jumbo, Vea y Disco, y arma la página con:
- ranking de qué súper está más barato en promedio,
- destacados del día (mayor ahorro, más descuento, qué bajó desde ayer),
- buscador, filtros por categoría y por súper,
- "Mi changuito": armás tu lista y te dice dónde te sale más barata la compra entera.

Página: https://xavlopz037.github.io/buscaprecios/

## Archivos
- `precios.py`: el programa que busca los precios.
- `productos.csv`: la lista de productos (la podés editar).
- `plantilla.html`: el diseño de la página.
- `.github/workflows/`: le dice a GitHub que lo corra todos los días.
- `docs/`: lo que genera solo (la página, `datos.json` y `historial.csv`). No tocar.

## Agregar o cambiar productos
Editá `productos.csv` desde GitHub (el lápiz). Cada renglón tiene:
- `categoria`: Almacén, Bebidas, Limpieza, etc.
- `producto`: el nombre que se ve en la página.
- `busqueda`: lo que escribirías en el buscador del súper (sin números: ej. `yerba playadito`).
- `debe_incluir`: palabras que tiene que tener el nombre. `;` separa palabras obligatorias,
  `|` separa alternativas (ej. `presto|prestopronta;polenta|maiz`).
- `excluir`: palabras que descartan el producto (ej. `light|zero|pack`).
- `tamano`: el tamaño exacto: `500g`, `1kg`, `1500ml`, `12u`. Así no compara 1 kg con 500 g.

## Probarlo en la compu
En la carpeta, abrí la ventana negra (cmd) y escribí `python precios.py`.
Tarda unos 5 minutos y deja la página en `docs/index.html` (abrila con doble clic).

## Si algo falla
Abajo de todo en la página está "Avisos técnicos". Mandame ese texto y lo ajustamos.
