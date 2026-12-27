# Forbidden dependencies

What this project may not borrow, so that the hard part is built here and not imported. `make lint` reads the names in the table's first column and fails if one is in `Cargo.lock` or is started by `src/`.

Allowed: a Markdown parser, a SQLite reader for the import only, terminal drawing, TOML, JSON, and the `git` program. These are not what this project is about. The programs below may run in `tests/` as references, never in `src/`.

| Name | Why not |
|---|---|
| `lychee` | Broken links are ours to find. It is the reference. |
| `lychee-lib` | The same, as a library. |
| `ripgrep` | Search is ours. It is the reference. |
| `rg` | The same, as a program. |
| `grep-searcher` | ripgrep's own search as a library. |
| `tantivy` | A search index is a second truth to keep right. |
| `zk` | Orphans are ours to find. It is GPL as well. |
| `joplin` | The import reads the file, and never runs the client: by its bare name that opens the real profile of whoever runs it. |
| `nb` | It is the notebook program itself. AGPL. |
| `obsidian-export` | Resolving wikilinks is ours. |
| `markdown-oxide` | The same. |
