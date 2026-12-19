# rails-to-cosmos ELPA

Personal Emacs package archive. A scheduled job checks for upstream changes
and publishes updates automatically. [Browse published versions](https://rails-to-cosmos.github.io/elpa/).

## Install

```elisp
(require 'package)
(add-to-list 'package-archives
             '("rails-to-cosmos" . "https://rails-to-cosmos.github.io/elpa/") t)
(package-refresh-contents)
(package-install 'table-view)
```

With `use-package`, after adding the archive above:

```elisp
(use-package table-view
  :ensure t
  :pin "rails-to-cosmos")
```

Emacs sorts legacy timestamps above release versions. If you have a timestamp
version of `danneskjold-theme`, `darr`, or `session-buffer-cycle`, delete that
package once with `M-x package-delete`, refresh the archive, and reinstall it.
The [component installer](#install-from-a-component-checkout) handles this
migration automatically. `cond-let` continues to use upstream snapshots.

## Packages

| Package | Source | Description |
| --- | --- | --- |
| `agnostic-llm` | [rails-to-cosmos/agnostic-llm](https://github.com/rails-to-cosmos/agnostic-llm) | AI coding agent CLI integration |
| `agnostic-translate` | [rails-to-cosmos/agnostic-translate](https://github.com/rails-to-cosmos/agnostic-translate) | Multilingual translation |
| `cond-let` | [tarsius/cond-let](https://github.com/tarsius/cond-let) | Conditional binding macros |
| `danneskjold-theme` | [rails-to-cosmos/danneskjold-theme](https://github.com/rails-to-cosmos/danneskjold-theme) | High-contrast Emacs theme |
| `darr` | [rails-to-cosmos/darr](https://github.com/rails-to-cosmos/darr) | Visual display layout editor |
| `makeel` | [rails-to-cosmos/makeel](https://github.com/rails-to-cosmos/makeel) | Makefile target picker and runner |
| `org-glance` | [rails-to-cosmos/org-glance](https://github.com/rails-to-cosmos/org-glance) | Org mode projections |
| `org-glance-llm` | [rails-to-cosmos/org-glance-llm](https://github.com/rails-to-cosmos/org-glance-llm) | LLM sessions for Org Glance headlines |
| `session-buffer-cycle` | [rails-to-cosmos/session-buffer-cycle](https://github.com/rails-to-cosmos/session-buffer-cycle) | Cycle through project session buffers |
| `table-view` | [rails-to-cosmos/table-view](https://github.com/rails-to-cosmos/table-view) | Declarative table views |
| `wasm-runtime` | [rails-to-cosmos/wasm-runtime](https://github.com/rails-to-cosmos/wasm-runtime) | Run WebAssembly in Emacs through Wasmtime |

### Build the wasm-runtime native module

The archive ships source for each platform. After installing or upgrading
`wasm-runtime`, use `M-x find-library RET wasm-runtime RET` to open the
installed library. From that buffer run `M-x compile` with the following
command, substituting the path to the extracted [Wasmtime 51.0.0 C API](https://github.com/bytecodealliance/wasmtime/releases/tag/v51.0.0)
for your OS and CPU.

```sh
make native WASMTIME_DIR=/path/to/wasmtime
```

Use Emacs 29.1 or later with module support, its development headers and
a C compiler. Restart Emacs if the previous module was already loaded.

## Build locally

Run these from the `elpa` checkout with uv, Eask, and Emacs installed.
uv provisions the Python version pinned in `.python-version`.

```sh
make build    # Build the archive into docs/
make update   # Fetch fresh sources and rebuild
make serve    # Build and serve at http://localhost:8080
```

## Add a package and publish

First-party packages use the Lisp header as the release version, following
`org-glance`'s `MAJOR.MINOR.PATCH.BUILD.YYYYMMDD.REV` format. Incrementing
a base field resets the lower fields and stamps the release date. The first
revision of the day is zero. Increment it for subsequent releases of the
same build that day.

For a component, declare its main file and payload in `packages.json` as in
[makeel](https://github.com/rails-to-cosmos/makeel/blob/master/packages.json).
Create `recipes/my-package` using the [MELPA recipe format](https://github.com/melpa/melpa#recipe-format).

```elisp
(my-package :fetcher github :repo "rails-to-cosmos/my-package"
            :branch "main" :make-targets ("package"))
```

Run `make publish` to fetch fresh sources, rebuild, commit `docs/`, and push.
GitHub Pages serves `docs/` from `main`.

Recipes with `:make-targets ("package")` use [`bin/packages.py`](bin/packages.py)
to build the same tarball for local installation and publication. Bump the
version when packaged content changes. The archive checks release hashes
against [`docs/release-digests.json`](docs/release-digests.json).

## Install from a component checkout

Run these from a component checkout such as `org-glance`. Set `ELPA_TOOLS` to
the absolute path to your ELPA checkout. Requires uv and Emacs 29.1+.

```sh
export ELPA_TOOLS="/path/to/elpa"
make package        # Build tarballs into dist/packages/
make install-emacs  # Install into ~/.emacs.d by default
make check-emacs    # Check installed packages against build receipts
make install-emacs DEV=1 EMACS_CONFIG=/path/to/test-profile
```

Set `EMACS` to select the executable. The profile can supply
`scripts/package-setup.el` to set archives and `package-user-dir`.

Release installs require a clean checkout. Use `DEV=1` for local same-version
changes or downgrades. The installer migrates legacy timestamp packages, saves
replaced directories under `EMACS_CONFIG/package-backups/install-*`, and
restores them if installation fails. Restart Emacs after installing.

## Test

```sh
make test
```

Set `PACKAGE_BUILD_DIR` to a `package-build` checkout and, if needed, `COMPAT_DIR`
to its `compat` dependency to include the archive build test.
