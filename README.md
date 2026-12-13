# skink-lsp

A Language Server Protocol (LSP) implementation for the [Skink](https://github.com/markoxley/skink) programming language, written in Skink itself.

## Features

- **Diagnostics** — Real-time type-checking and error reporting via the in-process resolver and checker
- **Project-aware embedded support** — Nearest-`skink.toml` target detection, Baby-Skink `mcu/*` module completion, and save-time compiler diagnostics delegated to `baby-skink --check`
- **Completion** — Keyword, identifier, and snippet completion
- **Hover** — Type information and documentation for symbols
- **Document Symbols** — Outline view of functions, structs, enums, and constants
- **Go-to-Definition** — Jump to symbol definitions within the project
- **Document Highlight** — Highlight occurrences of the symbol under the cursor
- **References** — Find all references to a symbol
- **Formatting** — Basic code formatting (indentation, spacing)
- **Semantic Tokens** — Syntax highlighting via LSP semantic tokens
- **Rename** — Rename symbols across the project

## Building

```bash
make
```

This requires the Skink compiler (`skink`) to be installed and the Skink standard library to be available at `../../skink/std` (the `std` directory inside the `skink` compiler repository). Override `SKINK_HOME` if your standard library is elsewhere:

```bash
make SKINK_HOME=/usr/local/lib/skink/std
```

## Installing

```bash
make install
```

This installs the `skink-lsp` and `skinkfmt` binaries to `/usr/local/bin/`
(override with `make PREFIX=/your/prefix install`).

## Editor Configuration

### VS Code

The `skink-vscode` extension (v0.5.0+) bundles LSP support. Configure it in your VS Code settings (`settings.json`):

```json
{
  "skink.lspPath": "/usr/local/bin/skink-lsp",
  "skink.enableLSP": true
}
```

If `skink.lspPath` is not set, the extension will search for `skink-lsp` on your `PATH`.

#### Baby-Skink projects

Baby-Skink editor integration requires skink-lsp 0.2.123 or newer and the
skink-vscode 0.6.3 API bridge. When started by an extension that supplies `initializationOptions.babySkink.cliPath`, the server asks that compiler for its module overlay with `baby-skink --print-module-home`. For each document it then resolves the nearest `skink.toml`:

- a manifest containing `[baby-skink]` selects the Baby-Skink module overlay for completion and delegates the expensive save-time check to `baby-skink --check`;
- a nearer manifest without `[baby-skink]` shadows outer embedded projects, so mixed host/firmware workspaces do not leak target-specific modules across the boundary;
- documents outside any project use the normal host `SKINK_HOME`.

`initializationOptions.babySkink.moduleHome` may be supplied to override overlay discovery. Configuration notifications also accept `{ "babySkink": { "cliPath": "...", "moduleHome": "..." } }` and republish target-sensitive diagnostics for open documents.

Or configure it manually in `clients.json` for editors that support LSP:

```json
{
  "languages": {
    "skink": {
      "command": "skink-lsp",
      "rootPatterns": ["Makefile", ".git"],
      "filetypes": ["skink"]
    }
  }
}
```

### Neovim (nvim-lspconfig)

```lua
local lspconfig = require('lspconfig')
lspconfig.skink.setup {
  cmd = { 'skink-lsp' },
  filetypes = { 'skink' },
  root_dir = lspconfig.util.root_pattern('Makefile', '.git'),
}
```

### Vim (coc.nvim)

```json
{
  "languageserver": {
    "skink": {
      "command": "skink-lsp",
      "filetypes": ["skink"],
      "rootPatterns": ["Makefile", ".git"]
    }
  }
}
```

### Emacs (eglot/lsp-mode)

```elisp
(add-to-list 'eglot-server-programs
             '(skink-mode . ("skink-lsp")))
```

## Architecture

```
skink-lsp/
├── Makefile              Build system
├── lsp.skink             Main entry point, server loop, stdio transport
├── version.skink         Version module
└── lsp/
    ├── documents.skink   Text document manager (tracks open files)
    ├── diagnostics.skink Diagnostics provider (host checker / baby-skink delegation)
    ├── project.skink     Nearest-manifest target detection
    ├── completion.skink  Completion provider (keywords, identifiers, snippets)
    ├── symbols.skink     Document symbol provider (uses parser AST)
    ├── hover.skink       Hover provider (type/declaration info)
    ├── definition.skink  Go-to-definition provider
    ├── formatting.skink  Document formatter
    └── utils.skink       Shared helpers (word extraction, ident chars)
```

The LSP communicates over stdio using the standard LSP framing format (`Content-Length: N\r\n\r\n` + JSON body). It uses the Skink standard library's `json` module for JSON-RPC serialization and the `lexer`, `parser`, `resolver`, `checker`, and `ast` modules for language analysis.

## License

MIT
