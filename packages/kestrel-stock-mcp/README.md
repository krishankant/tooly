# kestrel-stock-mcp

Kestrel Outfitters' stock levels and prices, as an MCP server: two read-only tools, no
private data, no credentials needed.

- `search(text)`: stock items whose name or SKU contains `text`, for example `tent`.
- `stock_level(sku)`: one item by SKU, for example `TEN-RDG2`.

Run it with your MCP client over stdio (pin the version):

    uvx kestrel-stock-mcp==1.0.0

Or over HTTP on your own machine:

    uvx kestrel-stock-mcp==1.0.0 --http 8020

Kestrel Outfitters is the made-up shop of the tooly course; this package is its chapter 14 example.

<!-- mcp-name: io.github.your-username/kestrel-stock-mcp -->
