# KAMIS Website Inspection Notes (`https://kamis.kilimo.go.ke`)

- **Inspected on**: 2026-12-18 (via HTTP/HTML inspection after Chrome DevTools remote debugging was unavailable locally; all content treated strictly as untrusted data).
- **robots.txt**: `https://kamis.kilimo.go.ke/robots.txt` returned HTTP `404` (no `Disallow` rules defined).
- **Market Prices URL**: `https://kamis.kilimo.go.ke/site/market` (HTTP `200`, ~46.5 KB HTML).
- **Rendering mechanism**: Server-rendered HTML `<table>` with GET query parameters and CodeIgniter-style offset pagination (`/site/market/{offset}?product={id}&per_page={n}`). No XHR/JSON API or CAPTCHA observed on the table view.
- **Columns observed**:
  `Commodity`, `Classification`, `Grade`, `Sex`, `Market`, `Wholesale`, `Retail`, `Supply Volume`, `County`, `Date`
- **Sample rows observed**:
  - `Dry Maize | White Maize | - | - | Ndanai Market | 45.56/Kg | 70.00/Kg | 45000.00 | Bomet | 2026-12-18`
  - `Dry Maize | White Maize | - | - | Oyugis | 57.78/Kg | 70.00/Kg | 17550.00 | Homa-bay | 2026-12-18`
  - `Dry Maize | White Maize | - | - | Eldoret Main | 55.00/Kg | 65.00/Kg | 150.00 | Uasin-Gishu | 2026-12-18`
- **Filter controls observed**:
  - `<select name="product">` (191 options). Relevant IDs:
    - `1`: Dry Maize
    - `29`: Beans Red Haricot (Wairimu)
    - `64`: Beans Rosecoco
    - `65`: Beans (Mwitemania)
    - `66`: Beans (Mwezi Moja)
    - `67`: Beans (Canadian wonder)
    - `183`: Beans Rosecoco (Nyayo)
    - `246`: Mixed Beans
    - `57`: Red Irish potato
    - `163`: White Irish Potatoes
  - `<select name="per_page">`: `10`, `50`, `100`, `500`, `1500`, `3000`
- **Scraper design notes**:
  - Use `per_page=3000` per product ID with 2.0-second polite delay between requests.
  - Parse price strings like `"45.56/Kg"` into numeric price + unit (`KES/kg`), treating `"-"` or empty strings as missing (`None`).
  - Sanitize all cell strings (strip control characters) and treat all values as untrusted data.
