#!/usr/bin/env bash
# Compile the driver, the corpus and both Haunt modules ahead of time (GUILE_AUTO_COMPILE=0
# elsewhere), so every serializer runs as compiled bytecode like Guile's own (sxml simple).
set -euo pipefail
. ./env.sh
rm -rf build && mkdir -p build/go
guile-3.0 -L . -L /work/cache/haunt-v0.4.0 -L /work/cache/haunt-2015 -c '
(use-modules (system base compile))
(for-each
 (lambda (pair)
   (let ((src (car pair)) (go (string-append "build/go/" (cdr pair) ".go")))
     (compile-file src #:output-file (string-append (getcwd) "/" go))
     (format #t "compiled ~a -> ~a~%" src go)))
 (list (cons "corpus.scm" "corpus")
       (cons "main.scm" "main")
       (cons "/work/cache/haunt-v0.4.0/haunt/html.scm" "haunt/html")
       (cons "/work/cache/haunt-2015/haunt/build/html.scm" "haunt/build/html")))'
