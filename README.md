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

## Build and verify a private snapshot

Use the private snapshot tool to assemble local `package.el` inputs from reviewed
artifacts. Run it with Python 3.13 or later and the target Emacs on PATH. Signed
inputs also require `gpgv`. Keep the review file, source evidence, package files,
and detached signatures in a private local directory. Building checks the
reviewed hashes and reads package descriptors without executing package Lisp.
Run builds and verification with networking disabled.

The review JSON has one `packages` array. Each entry has these exact fields.

```json
{
  "packages": [
    {
      "name": "org-contrib",
      "version": "0.8",
      "kind": "tar",
      "dependencies": {"emacs": "25.1", "org": "9.4.6"},
      "sha256": "<64 lowercase hexadecimal characters>",
      "source": {
        "archive": "nongnu",
        "upstream": "https://git.sr.ht/~bzg/org-contrib",
        "signer": "0327BE68D64D9A1A66859F15645357D2883A0966"
      }
    }
  ]
}
```

Use a package name beginning with a lowercase ASCII letter and containing only
lowercase ASCII letters, digits, `+`, `_`, and `-`. Versions and minimum
versions are dot-separated nonnegative integers. Use an empty object for a
package without dependencies. The input file is `NAME-VERSION.tar` for `tar`
or `NAME-VERSION.el` for `single`. A tar must have a matching `NAME-VERSION/`
root and `NAME-pkg.el` descriptor. A single file uses the usual Emacs Lisp
package header.

Every source object has an `archive` and an HTTPS `upstream` URL. The remaining
fields depend on the source.

| Archive | Additional fields |
| --- | --- |
| `gnu`, `nongnu` | `signer` is the full uppercase hexadecimal fingerprint of the signing key. Supply a sibling `NAME-VERSION.tar.sig` or `NAME-VERSION.el.sig` and pass the explicitly trusted keyring with `--keyring`. |
| `melpa-stable` | `commit` is the reviewed upstream commit and `recipe_commit` is the reviewed MELPA recipe revision. |
| `melpa-snapshot` | `commit` and `recipe_commit` are the reviewed revisions, and `reason` explains the exception. |
| `first-party` | `commit` is the reviewed upstream commit. |

Use full lowercase 40- or 64-character hexadecimal commit IDs. Check upstream
archive metadata and review unsigned sources and recipes before preparing these
inputs. Retain the signed source metadata, detached signatures, and keyring for
a repeatable review.

```sh
python3 bin/private-snapshot.py build --review /path/to/review.json \
  --artifacts /path/to/inputs --name org-pilot --keyring /path/to/keys.gpg

# Supply the manifest digest recorded by the independent review.
python3 bin/private-snapshot.py verify --name org-pilot --digest "$PINNED_MANIFEST_SHA256"

python3 bin/private-snapshot.py build --review /path/to/next-review.json \
  --artifacts /path/to/next-inputs --name next-pilot --keyring /path/to/keys.gpg \
  --previous org-pilot --previous-digest "$PINNED_MANIFEST_SHA256"
```

The build prints the SHA-256 of `.private-snapshots/NAME/manifest.json`. The
manifest binds the package fields, exact artifacts, and the deterministic local
`archive-contents`. Record the digest outside the archive after reviewing the
candidate. Pass that independent pin when verifying a copied snapshot before
pointing an isolated Emacs profile at its local archive. Verification checks the
exact file set, file digests, index, and tar paths. Later builds also verify the
previous pinned snapshot and reject changed bytes for an equivalent version.
The directory is private and Git-ignored. Promotion and live installation require
a separate decision.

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
