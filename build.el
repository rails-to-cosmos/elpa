;;; build.el --- Build the rails-to-cosmos ELPA archive -*- lexical-binding: t; -*-

;; Builds every recipe in recipes/ into docs/ (archive-contents + the package
;; .el/.tar files), then writes a .nojekyll marker and a small index.html so the
;; result is a GitHub-Pages-servable ELPA.  Run via `make build' (Eask puts
;; package-build on the load-path); commit docs/ and push, with Pages set to
;; deploy from the main branch's /docs folder.

;;; Code:

(require 'package-build)

(defconst rce/root
  (file-name-directory (or load-file-name buffer-file-name default-directory)))

(setq package-build-recipes-dir (expand-file-name "recipes/" rce/root)
      package-build-archive-dir (expand-file-name "docs/" rce/root)
      package-build-working-dir (expand-file-name ".working/" rce/root)
      ;; Snapshot builds from the latest commit; flip to t to build stable
      ;; versions from git tags instead.
      package-build-stable nil)

;; Preserve timestamp ordering for third-party snapshots.
(setq package-build-snapshot-version-functions
      (list #'package-build-timestamp-version))

(defun rce-run (program &rest args)
  (with-temp-buffer
    (let ((status (apply #'call-process program nil '(t t) nil args)))
      (princ (buffer-string) 'external-debugging-output)
      (unless (eq status 0)
        (error "%s failed (rc=%s): %s\n%s"
               program status (mapconcat #'identity args " ")
               (buffer-string))))))

(defun rce-build-component (recipe)
  (let* ((name (symbol-name (car recipe)))
         (spec (cdr recipe))
         (repo (plist-get spec :repo))
         (branch (plist-get spec :branch))
         (checkout (expand-file-name (concat "components/" repo) package-build-working-dir))
         (emacs (expand-file-name invocation-name invocation-directory)))
    (unless (file-directory-p (expand-file-name ".git" checkout))
      (make-directory (file-name-directory checkout) t)
      (rce-run "git" "clone" "--branch" branch (concat "https://github.com/" repo ".git") checkout))
    (rce-run "git" "-C" checkout "fetch" "origin" branch)
    (rce-run "git" "-C" checkout "checkout" "--detach" (concat "origin/" branch))
    (rce-run "uv" "run" "--project" rce/root "--locked" "--managed-python"
             (expand-file-name "bin/packages.py" rce/root)
             "build" "--source" checkout "--package" name
             "--output" package-build-archive-dir "--emacs" emacs "--publish")))

(defun rce/index-html ()
  "Return a minimal index.html listing the built packages."
  (let* ((ac (with-temp-buffer
               (insert-file-contents (expand-file-name "archive-contents" package-build-archive-dir))
               (goto-char (point-min))
               (read (current-buffer))))
         (pkgs (cdr ac))
         (rows (mapconcat
                (lambda (entry)
                  (let* ((name (car entry))
                         (v (aref (cdr entry) 0))
                         (desc (aref (cdr entry) 2)))
                    (format "<tr><td><code>%s</code></td><td>%s</td><td>%s</td></tr>"
                            name (mapconcat #'number-to-string v ".") desc)))
                (sort (copy-sequence pkgs)
                      (lambda (a b) (string< (symbol-name (car a)) (symbol-name (car b)))))
                "\n")))
    (concat
     "<!doctype html><meta charset=utf-8>"
     "<title>rails-to-cosmos ELPA</title>"
     "<style>body{font:15px/1.5 system-ui,sans-serif;max-width:44rem;margin:3rem auto;padding:0 1rem}"
     "code,pre{background:#f4f4f4;border-radius:4px}pre{padding:1rem;overflow:auto}"
     "table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #ddd;padding:.4rem .6rem;text-align:left}</style>"
     "<h1>rails-to-cosmos ELPA</h1>"
     "<p>A personal Emacs package archive.  Add it, then install:</p>"
     "<pre>(add-to-list 'package-archives\n"
     "             '(\"rails-to-cosmos\" . \"https://rails-to-cosmos.github.io/elpa/\") t)\n"
     "(package-refresh-contents)</pre>"
     "<h2>Packages</h2><table><tr><th>Package</th><th>Version</th><th>Description</th></tr>\n"
     rows
     "\n</table>")))

(defun rce-build-source-release (name)
  "Use the same release version as the platform-specific tarballs."
  (let ((package-build-snapshot-version-functions (list #'package-build-header-version)))
    (package-build-archive name))
  ;; Emacs 29 rejects the top-level PaxHeader emitted by macOS bsdtar.
  (when (eq (package-build--tar-type) 'bsd)
    (dolist (tar (directory-files package-build-archive-dir t
                                  (concat "^" (regexp-quote name) "-[0-9.]+\\.tar$")))
      (let ((output (concat tar ".ustar")))
        (rce-run package-build-tar-executable "--format=ustar" "-cf" output (concat "@" tar))
        (rename-file output tar t)))))

(defun rce-check-release-versions (names)
  "Check the published versions of first-party packages in NAMES."
  (let ((entries (with-temp-buffer
                   (insert-file-contents (expand-file-name "archive-contents" package-build-archive-dir))
                   (cdr (read (current-buffer))))))
    (dolist (name names)
      (let* ((entry (assq name entries))
             (version (and entry (aref (cdr entry) 0))))
        (unless (and (= (length version) 6)
                     (seq-every-p #'natnump version)
                     (<= 10000101 (nth 4 version) 99991231))
          (error "%s requires MAJOR.MINOR.PATCH.BUILD.YYYYMMDD.REV, got %S" name version))))))

(defun rce-build-archive ()
  (let (releases)
    (dolist (name (package-recipe-recipes))
      (let ((recipe (with-temp-buffer
                      (insert-file-contents (expand-file-name name package-build-recipes-dir))
                      (read (current-buffer)))))
        (when (string-prefix-p "rails-to-cosmos/" (plist-get (cdr recipe) :repo))
          (push (car recipe) releases))
        (cond ((member "package" (plist-get (cdr recipe) :make-targets))
               (rce-build-component recipe))
              ((equal name "wasm-runtime") (rce-build-source-release name))
              (t (package-build-archive name)))))
    (package-build-dump-archive-contents)
    (rce-check-release-versions releases))
  (with-temp-file (expand-file-name ".nojekyll" package-build-archive-dir))
  (with-temp-file (expand-file-name "index.html" package-build-archive-dir)
    (insert (rce/index-html))))

(defun rce-rebuild-archive ()
  (let* ((destination (directory-file-name package-build-archive-dir))
         (workspace (expand-file-name ".archive-build" rce/root))
         (staged (expand-file-name "staged" workspace))
         (previous (expand-file-name "previous" workspace))
         (create-lockfiles t))
    (lock-file destination)
    (unwind-protect
        (progn
          ;; Recover the digest ledger if an earlier build stopped during activation.
          (when (file-directory-p previous)
            (if (file-exists-p destination)
                (when (file-directory-p staged)
                  (error "ELPA activation conflict; previous archive retained at %s" previous))
              (rename-file previous destination)))
          (when (file-directory-p workspace)
            (delete-directory workspace t))
          (make-directory workspace)
          (unwind-protect
              (progn
                ;; package-build selects entries by modification time.
                (if (file-directory-p destination)
                    (copy-directory destination staged t)
                  (make-directory staged))
                (let ((package-build-archive-dir (file-name-as-directory staged)))
                  (rce-build-archive))
                (let ((inhibit-quit t))
                  (when (file-directory-p destination)
                    (rename-file destination previous))
                  (rename-file staged destination)))
            (when (and (file-directory-p previous) (not (file-exists-p destination)))
              (rename-file previous destination))
            (unless (and (file-directory-p previous) (file-directory-p staged))
              (delete-directory workspace t))))
      (unlock-file destination))))

(rce-rebuild-archive)
(message "ELPA built into %s" package-build-archive-dir)

;;; build.el ends here
