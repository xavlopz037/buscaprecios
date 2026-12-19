# Buscaprecios · Ofertas del Valle

Todos los días a las 8 de la mañana busca 25 productos básicos en Carrefour, ChangoMás,
Jumbo, Vea, Disco y La Anónima, y arma una página con el más barato de cada uno.

## Cómo ponerlo a andar (una sola vez, 15 minutos, desde la compu)
1. Creá una cuenta gratis en github.com.
2. Arriba a la derecha: "+" → "New repository". Nombre: `buscaprecios`. Marcá "Public". "Create repository".
3. En el repositorio nuevo: "uploading an existing file". Arrastrá TODO el contenido de esta carpeta
   (incluida la carpeta `.github`; si no la ves, activá "ver archivos ocultos"). "Commit changes".
4. Pestaña "Actions" → "Precios del día" → "Run workflow". Esperá 2–3 minutos (se crea la carpeta `docs`).
5. Pestaña "Settings" → "Pages" → en "Branch" elegí `main` y la carpeta `/docs` → "Save".
6. Tu página queda en: `https://TU-USUARIO.github.io/buscaprecios/` (abrila desde el celu y guardala).

## Cambiar los productos
Editá `productos.csv` desde GitHub (el lápiz):
- `busqueda`: lo que escribirías en el buscador del súper.
- `debe_incluir`: palabras que tiene que tener el nombre. `;` separa palabras obligatorias,
  `|` separa alternativas (ej: `1 kg|1kg|1000`).
- `excluir`: palabras que descartan el producto (ej: `light|zero`).

## Archivos que genera
- `docs/index.html`: la tabla del día, con el más barato en verde y las 5 mayores diferencias.
- `docs/historial.csv`: todos los precios de todos los días (sirve para ver si algo subió).

## Si algo falla
En la página, abajo, aparece "Errores de esta corrida". Mandame ese texto y lo ajustamos.
