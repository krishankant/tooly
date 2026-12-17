# 14 · Publishing a server for strangers

**[← Course plan](../COURSE_PLAN.md)** · **Previous: [13 Trusting other people's servers](13-trusting-servers.md)**

---

Chapter 13 was about running someone else's server. This chapter turns that around: Kestrel publishes a server for everyone. `kestrel-stock-mcp` offers the shop's public stock levels and prices, with no customer data. Anyone can install it, and anyone's agent can call Kestrel's hosted copy. That raises four questions this chapter answers in the lab: how a client Kestrel has never heard of logs in (**Client ID Metadata Documents**), how the server becomes a package someone can run with one command (`uv build`, `uvx`), how people find it and know it's really Kestrel's (the **MCP Registry** and `server.json`), and how Kestrel releases a new version without breaking the people already using it (a **compatibility check**).

**What the lab relaxes, plainly:**

- **http on localhost for client metadata.** The specification's draft requires `https` for a client's metadata URL; the lab fetches `http://127.0.0.1` only.
- **The identity provider is a stand-in.** `tooly auth-server` logs users in by name, with no password, as in every chapter since 07.
- **Nothing is published.** The package is built and run from a local file; `server.json` is validated against the registry's schema but never sent. The name in it says `your-username`.

## Words you'll meet

| Term | Plain meaning | Where it shows up |
| --- | --- | --- |
| **Client ID Metadata Document (CIMD)** | A small JSON file a client publishes at a URL; the URL is its client id. | `tooly/auth/cimd.py` |
| **Dynamic Client Registration (DCR)** | The older way: a client asks the auth server to create an id for it. Deprecated in 2026-07-28. | the authorization spec |
| **SSRF** | Server-side request forgery: tricking a server into fetching a URL the attacker can't reach themselves. | the 127.0.0.1-only rule |
| **Wheel** | A built Python package (`.whl`) that installs without building anything. | `uv build` |
| **MCP Registry** | A public catalogue of MCP servers: names, descriptions, where to get them. | `server.json` |
| **Namespace** | The part of a registry name before the `/` (like `io.github.alice`), which the registry checks you own. | `io.github.your-username/…` |
| **Breaking change** | A change after which a call that used to work can fail. | `tooly compat` |

## 1. The idea in one sentence

**A public server meets strangers in three places (logging in, installing, and updating), and each needs a way to trust without having met: a client proves who it is by what it publishes at its own URL, a package proves who published it by where it's registered, and a release proves it's safe by comparing its tools with the last one.**

## 2. An analogy: a visiting researcher at a library

A library can't issue cards to every researcher in the world in advance. Instead a visiting researcher brings a letter on their own university's letterhead, and the librarian checks the letterhead is really from that university (CIMD: the client's description lives on the client's own domain). The library's catalogue lists each book with its publisher, and a publisher can only list books under its own imprint (the registry's namespaces). When the library replaces an edition, it checks that the chapters people cite still exist (the compatibility check).

**Where the analogy breaks:** a librarian reading a letter can't be tricked into opening the library's own safe. An auth server fetching a URL a stranger chose *can* be pointed at something private, like a cloud provider's internal metadata address. Fetching is the dangerous step, not reading.

## 3. The generic architecture

```mermaid
sequenceDiagram
    participant C as stranger's client<br/>id = https://agents.example/stockbot.json
    participant AS as Kestrel's auth server
    participant D as agents.example<br/>(the client's own site)
    participant S as kestrel-stock-mcp
    C->>AS: authorize, client_id = the URL
    AS->>AS: URL allowed? (scheme, host, path)
    AS->>D: GET the URL (no redirects, 5 s, 5 kB)
    D-->>AS: {"client_id": the URL, "redirect_uris": [...]}
    AS->>AS: client_id equals the URL? redirect_uri listed?
    AS-->>C: code → token for the stock server
    C->>S: tools/call search, with the token
```

*In words: the stranger's client uses a URL as its client id. Kestrel's auth server first checks the URL is one it's willing to fetch, then fetches it with strict limits on time, size and redirects. The document must name itself (its `client_id` must be exactly the URL it came from) and list the redirect URIs the client may use. If all of that holds, the login goes on as for any other client, and the client gets a token for the public stock server. Nothing is stored: the next login fetches the document again.*

## 4. Real examples

**Why DCR was deprecated.** The 2026-07-28 authorization specification says: "Authorization servers and MCP clients SHOULD support OAuth Client ID Metadata Documents", and "Dynamic Client Registration is deprecated and retained for backwards compatibility with authorization servers that do not support Client ID Metadata Documents." With DCR, every client that asks gets a new registration stored on the auth server, and nothing ties it to a real identity. With CIMD the auth server stores nothing, and the client's identity is a URL on a domain someone controls.

**Fetching is the risk.** The CIMD draft has a section on it: "Authorization servers MUST NOT fetch a Client ID Metadata Document URL or any URLs contained within a Client ID Metadata Document that resolve to special-use IP addresses". It also allows exactly what this lab does, for development only: servers "MAY relax this restriction to allow fetching from loopback addresses when the authorization server itself is also running on a loopback address".

**Names on a package say nothing by themselves.** Chapter 13's postmark-mcp was published on npm under a name that looked like the email company's, by someone who wasn't the company. The MCP Registry answers part of this: "The MCP Registry uses namespace authentication to ensure that servers come from their claimed sources." It's explicit about what it doesn't do: it relies "on the broader ecosystem for security scanning of actual server code", and it "does not verify that you control the remote URL." And at the time of writing: "The MCP Registry is currently in preview."

## 5. Tutorial: build, register, log in, release

### The package

`packages/kestrel-stock-mcp/` is a normal Python package with one entry point:

```toml title="packages/kestrel-stock-mcp/pyproject.toml"
[project]
name = "kestrel-stock-mcp"
version = "1.0.0"
description = "Kestrel Outfitters' public stock levels and prices, as an MCP server"
readme = "README.md"
requires-python = ">=3.12"
dependencies = ["mcp>=2.3,<3"]

[project.scripts]
kestrel-stock-mcp = "kestrel_stock_mcp:main"
```

`uv build packages/kestrel-stock-mcp --out-dir dist`:

```text
Building source distribution...
Building wheel from source distribution...
Successfully built dist/kestrel_stock_mcp-1.0.0.tar.gz
Successfully built dist/kestrel_stock_mcp-1.0.0-py3-none-any.whl
kestrel_stock_mcp-1.0.0-py3-none-any.whl
kestrel_stock_mcp-1.0.0.tar.gz
```

Two files: a source archive (`.tar.gz`) and a wheel (`.whl`). PyPI would get both. Then run it the way a user would, with `uvx`, here from the local wheel instead of PyPI, connected over stdio by a small client that lists the tools and calls one:

```text
Installed 29 packages in 39ms
tools: ['search', 'stock_level']
stock_level(TEN-RDG2) -> TEN-RDG2: Ridge 2 tent, $249.00, 4 in stock
```

uv's documentation: "Tools are installed into temporary, isolated environments when using uvx." The 29 packages are `mcp` and everything it depends on, installed beside the tool, not into the user's own Python. A user would run `uvx kestrel-stock-mcp==1.0.0`: chapter 13's rule (an exact version) applies to Kestrel's users too, so the README shows it that way.

### The registry entry

The registry doesn't host packages; it lists them. Each entry is a `server.json`:

```json title="packages/kestrel-stock-mcp/server.json"
{
  "$schema": "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
  "name": "io.github.your-username/kestrel-stock-mcp",
  "title": "Kestrel stock",
  "description": "Stock levels and prices for Kestrel Outfitters, the tooly course's example shop",
  "version": "1.0.0",
  "packages": [
    {
      "registryType": "pypi",
      "registryBaseUrl": "https://pypi.org",
      "identifier": "kestrel-stock-mcp",
      "version": "1.0.0",
      "transport": {
        "type": "stdio"
      }
    }
  ]
}
```

The name has two parts. `io.github.your-username` is the namespace: publishing with GitHub login, it must be `io.github.` followed by the GitHub account that logs in, so the registry knows the publisher owns it. `kestrel-stock-mcp` is the server. The registry also checks the package belongs to the same publisher: for PyPI, "by checking for the existence of an mcp-name: $SERVER_NAME string in the package README". The package's README ends with:

```markdown title="packages/kestrel-stock-mcp/README.md"
<!-- mcp-name: io.github.your-username/kestrel-stock-mcp -->
```

It's an HTML comment, so it doesn't show on PyPI's page, but it's in the README text the registry reads. Validating `server.json` against the registry's published schema, and then a copy with two mistakes to show the check can fail:

```text
schema: https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json | meta: http://json-schema.org/draft-07/schema#
errors: 0
--- a copy with two mistakes (negative control)
schema: https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json | meta: http://json-schema.org/draft-07/schema#
errors: 2
 - 'no-slash' does not match '^[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+$'
 - 'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx' is too long
```

The good file has 0 errors. The bad copy has 2: its name has no `/` (the schema's pattern requires `namespace/name`), and its description is 101 characters where the schema allows at most 100. Kestrel's description is 79.

Publishing is the step this course doesn't take. It would be: publish the package to PyPI with the real namespace in the README, install the registry's `mcp-publisher` tool, log in with GitHub, and run its publish command. Every one of those leaves something public that can't be fully taken back.

### Strangers' clients: CIMD

Kestrel's auth server accepts a client id that is a URL. These are the checks, in order; every one refuses on doubt:

```python title="tooly/auth/cimd.py"
    if url.scheme not in ("http", "https"):
        raise Refused("the client_id must be an http(s) URL")
    if url.hostname not in LAB_HOSTS:
        raise Refused("only documents on 127.0.0.1 are fetched in this lab")
    if not url.path.strip("/"):
        raise Refused("the URL must have a path")
```

and, once fetched (no redirects, at most 5 seconds and 5 kB):

```python title="tooly/auth/cimd.py"
    if doc.get("client_id") != client_id:
        raise Refused("the document's client_id is not its own URL")   # it may only describe itself
```

That last rule is the heart of CIMD. The draft says the document's `client_id` "MUST match the Client Identifier URL, which MUST also match the URL that the authorization server used to fetch the document". A page on one site can't describe a client on another.

Start `uv run tooly auth-server`, then `uv run python examples/ch14/stranger_client.py`. It serves three documents on port 8030 and the stock server (requiring tokens) on 8020, then logs in as a client the auth server has never seen:

```text
--- logging in as client http://127.0.0.1:8030/agents/stockbot.json (never registered)
    [8030] the auth server fetched /agents/stockbot.json
    got a token (280 characters)
    search(tent) -> TEN-RDG2: Ridge 2 tent, $249.00, 4 in stock
                     TEN-SUM3: Summit 3 tent, $389.00, 0 in stock
--- three documents the auth server refuses
    [8030] the auth server fetched /agents/impostor.json
claims to be someone else: authorize refused: {"error":"invalid_client","error_description":"client metadata document refused: the document's client_id is not its own URL"}
    [8030] the auth server fetched /agents/huge.json
larger than 5 kB: authorize refused: {"error":"invalid_client","error_description":"client metadata document refused: the document is larger than 5 kB"}
cloud metadata address: authorize refused: {"error":"invalid_client","error_description":"client metadata document refused: only documents on 127.0.0.1 are fetched in this lab"}
```

The first login fetched `/agents/stockbot.json` once, and the client got a token and searched. The refusals:

- **impostor.json** names a different `client_id`: fetched, then refused.
- **huge.json** is over 5 kB: the server stopped reading at 5 kB and refused. It never holds a large document in memory.
- **The cloud metadata address** (169.254.169.254, where cloud machines get their credentials) was refused *without being fetched*: there's no `[8030]` line for it. The host check comes before any request, which is the point.

A production auth server would require `https`, fetch from any public host, and refuse names that *resolve* to private or special addresses (a public name can point at 127.0.0.1). The lab's one-host rule is simpler and stricter, and it's only for the lab.

### Releasing a new version without breaking callers

Before releasing, compare the new version's `tools/list` with the old one. `tooly compat OLD NEW` does that. A change is breaking when a call that worked before can now fail:

```python title="tooly/compat.py"
    for p in sorted(new_props.keys() - old_props.keys()):
        if p in new_req:
            changes.append(Change(name, "parameter added", True, f"required {p}: old callers don't send it"))
        else:
            changes.append(Change(name, "parameter added", False, f"optional {p}"))
```

`examples/ch14/compat_check.py` compares version 1 (as packaged) with two candidates: version 2 adds an optional `limit`, version 3 renames `text` to `query`, adds a required `warehouse` and drops `stock_level`:

```text
--- v1 -> v2
ok       search: parameter added: optional limit
0 breaking
--- v1 -> v3
ok       search: description: changed: models read this; review it ('Search stock items by name or SKU, for example "tent" or "TEN-RDG2". Case doesn\'t matter.' -> "Search one warehouse's stock by name or SKU.")
BREAKING search: parameter removed: text
BREAKING search: parameter added: required query: old callers don't send it
BREAKING search: parameter added: required warehouse: old callers don't send it
BREAKING stock_level: tool removed: stock_level is gone
4 breaking
```

Version 2: 0 breaking, release it. Version 3: 4 breaking (one removed parameter, two new required ones, one removed tool), so it needs a new major version, or better, keep the old names working alongside the new ones. The changed description isn't breaking but is listed anyway, because models read descriptions and act on them; for Kestrel's users with chapter 13's pins, a changed description also means their gateway hides the tool until they re-approve it.

**What it doesn't check:** output schemas. If version 3 had removed a field from `stock_level`'s structured result, a client reading that field would break and this check would say nothing. It also can't see behaviour: a tool that returns different numbers under the same definition passes.

### A non-goal: MCP Apps

The MCP Apps extension lets "servers return interactive HTML interfaces (data visualizations, forms, dashboards) that render directly in the chat." For a public server that's UI written by Kestrel and shown inside other people's hosts, and UI from a server Kestrel's users don't control when the roles are reversed. The extension's answer is the host's sandbox: "MCP Apps run in a sandboxed iframe controlled by the host." The stock server returns text only, so none of this applies here. A gateway relaying apps would have to pin their HTML like chapter 13 pins tool definitions, because the page is as much a part of what the user is shown as a description is.

## Self-check

1. Why must a CIMD document's `client_id` equal the URL it was fetched from?
2. The metadata-address login was refused with no `[8030]` line. Why does the order of the checks matter?
3. What does the registry's namespace check prove, and what doesn't it prove?
4. Version 2 added an optional parameter. Why isn't that breaking, when adding a required one is?
5. Name two changes `tooly compat` would miss.

<details><summary>Answers</summary>

1. Otherwise anyone could publish a document on their own site claiming to be another client, and use that client's name and redirect URIs. Only the owner of a URL can put a document at it.
2. The host check must run before any request: a check after fetching would already have sent the request to the internal address, which is the attack (SSRF), even if the result is then thrown away.
3. That whoever published the entry controls the namespace (a GitHub account or a domain) and, through `mcp-name`, the package. Not that the code is safe, and not that the publisher controls a remote URL listed in the entry.
4. Old callers don't send it, and the server doesn't require it, so their calls still work. A new required parameter is missing from every old call, so they fail.
5. Any two of: a removed or retyped field in an output schema; a change in behaviour behind the same definition; a changed meaning of an existing parameter that keeps its name and type.

</details>

## Key terms

- **CIMD**: a client id that is a URL to a JSON document describing the client; fetched, checked, never stored.
- **DCR**: per-client registration on the auth server; deprecated in 2026-07-28.
- **SSRF**: making a server fetch somewhere it shouldn't; refused before fetching.
- **`server.json` / MCP Registry**: a catalogue entry; the namespace proves who published it, not what the code does.
- **`mcp-name`**: the README line that ties a PyPI package to a registry name.
- **Breaking change**: a call that used to work can fail; checked by comparing `tools/list` before release.
- **MCP Apps**: interactive UI from a server, shown in the host's sandbox; not used here.

## Sources

- MCP specification 2026-07-28, authorization: <https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization>
- IETF draft, OAuth Client ID Metadata Document: <https://datatracker.ietf.org/doc/draft-ietf-oauth-client-id-metadata-document/>
- MCP Registry, about: <https://modelcontextprotocol.io/registry/about>
- MCP Registry, quickstart: <https://modelcontextprotocol.io/registry/quickstart>
- MCP Registry, package types: <https://modelcontextprotocol.io/registry/package-types>
- MCP Registry, `server.json` schema: <https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json>
- uv, using tools: <https://docs.astral.sh/uv/guides/tools/>
- uv, building and publishing a package: <https://docs.astral.sh/uv/guides/package/>
- MCP Apps extension: <https://modelcontextprotocol.io/extensions/apps/overview>
