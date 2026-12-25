;;; Driver: one serializer per process.
;;;   main sanity <variant>              the article's own example + doctype, checked against fixed strings
;;;   main render <variant> <dir>        the 50 documents as <dir>/NN-name.html (+ expected trees, manifest)
;;;   main bench  <variant> <out.json>   1 warm-up + 11 timed runs of 10,000 conversions each
;;; <variant>: xml          Guile's (sxml simple) sxml->xml          (Before)
;;;            xml-hack     the same, on trees where every empty non-void element got the
;;;                         article's "" workaround written in (Before, done by hand)
;;;            haunt-2015   Haunt e3a548b (haunt build html)          (the article's module, 2015-04-10)
;;;            haunt-0.4.0  Haunt v0.4.0 (haunt html) sxml->html      (After, latest release)
(define-module (main)
  #:use-module (corpus)
  #:use-module (ice-9 match)
  #:use-module (ice-9 format)
  #:use-module (srfi srfi-1)
  #:export (main))

(define variants
  '(("xml" (sxml simple) sxml->xml "sxml/simple")
    ("xml-hack" (sxml simple) sxml->xml "sxml/simple")
    ("haunt-2015" (haunt build html) sxml->html "haunt/build/html")
    ("haunt-0.4.0" (haunt html) sxml->html "haunt/html")))

(define (die fmt . args)
  (apply format (current-error-port) (string-append "FAIL: " fmt "~%") args)
  (exit 1))

(define (serializer name)
  (match (assoc name variants)
    ((_ mod proc file)
     (let ((go (search-path %load-compiled-path file '(".go"))))
       (unless go (die "~a has no compiled .go on the load path" file))
       (format #t "~a: ~a from ~a~%" name proc
               (let ((i (string-contains go "build/go/")))
                 (if i (substring go i) (string-append "Debian's ccache/" file ".go")))))
     (module-ref (resolve-interface mod) proc))
    (#f (die "unknown variant ~s" name))))

;; The article's workaround: (script (@ (src "foo.js")) "") instead of (script (@ (src "foo.js"))).
(define html-void
  '(area base br col embed hr img input link meta source track wbr))

(define (hack tree)
  (match tree
    (((? symbol? tag) ('@ attrs ...))
     (if (memq tag html-void) tree (list tag (cons '@ attrs) "")))
    (((? symbol? tag) ('@ attrs ...) body ...) (cons* tag (cons '@ attrs) (map hack body)))
    (((? symbol? tag)) (if (memq tag html-void) tree (list tag "")))
    (((? symbol? tag) body ...) (cons tag (map hack body)))
    ((nodes ...) (map hack nodes))
    (x x)))

(define (tree-for name doc body)
  (let ((tree (document doc body)))
    (if (string=? name "xml-hack") (hack tree) tree)))

(define (render proc tree)
  (call-with-output-string (lambda (port) (proc tree port))))

;; The article's example, verbatim apart from the address, and what each variant must print.
(define article-example
  '((script (@ (src "foo.js")))
    "Copyright © 2015  Example Author <example.org>"))

(define expected
  '(("xml"
     "<script src=\"foo.js\" />Copyright © 2015  Example Author &lt;example.org&gt;"
     "<doctype>html</doctype>")
    ("xml-hack"
     "<script src=\"foo.js\"></script>Copyright © 2015  Example Author &lt;example.org&gt;"
     "<doctype>html</doctype>")
    ("haunt-2015"
     "<script src=\"foo.js\"></script>Copyright &copy; 2015  Example Author &lt;example.org&gt;"
     "<!DOCTYPE html>")
    ("haunt-0.4.0"
     "<script src=\"foo.js\"></script>Copyright © 2015  Example Author &lt;example.org&gt;"
     "<!DOCTYPE html>")))

(define (check-corpus)
  (let ((names (map car corpus)))
    (unless (= (length corpus) 50) (die "corpus has ~a documents, want 50" (length corpus)))
    (unless (= (length (delete-duplicates names)) 50) (die "corpus names are not unique"))
    (format #t "corpus: ~a documents, ~a categories~%" (length corpus)
            (length (delete-duplicates (map cadr corpus))))))

(define (sanity name)
  (check-corpus)
  (let* ((proc (serializer name))
         (got (render proc (if (string=? name "xml-hack") (hack article-example) article-example)))
         (doctype (render proc '(doctype "html"))))
    (match (assoc name expected)
      ((_ want-example want-doctype)
       (format #t "article example -> ~a~%" got)
       (format #t "(doctype \"html\") -> ~a~%" doctype)
       (unless (string=? got want-example) (die "example: want ~s" want-example))
       (unless (string=? doctype want-doctype) (die "doctype: want ~s" want-doctype))
       (format #t "sanity ok: ~a prints what its source says it should~%" name)))))

(define (write-file path text)
  (call-with-output-file path (lambda (port) (display text port))))

(define (render-all name dir)
  (check-corpus)
  (let ((proc (serializer name)))
    (for-each
     (lambda (i entry)
       (match entry
         ((doc cat body)
          (let* ((tree (tree-for name doc body))
                 (stem (format #f "~a/~2,'0d-~a" dir i doc))
                 (html (render proc tree)))
            (when (string-null? html) (die "~a rendered nothing" doc))
            ;; The doctype line is the same for every variant (see corpus.scm).
            (write-file (string-append stem ".html") (string-append "<!DOCTYPE html>" html))
            ;; The expected tree is always the plain document: "" children add nothing to the DOM.
            (call-with-output-file (string-append stem ".json")
              (lambda (port) (tree->json (document doc body) port)))))))
     (iota (length corpus) 1) corpus)
    (call-with-output-file (string-append dir "/manifest.json")
      (lambda (port)
        (format port "{\"variant\": ~s, \"docs\": [" name)
        (for-each (lambda (i entry)
                    (format port "~a{\"n\": ~a, \"name\": ~s, \"category\": ~s}"
                            (if (= i 1) "" ", ") i (car entry) (symbol->string (cadr entry))))
                  (iota (length corpus) 1) corpus)
        (display "]}\n" port)))
    (format #t "wrote ~a documents to ~a~%" (length corpus) dir)))

(define (bench name out)
  (check-corpus)
  (let* ((proc (serializer name))
         (trees (map (match-lambda ((doc cat body) (tree-for name doc body))) corpus))
         (reps 200)                     ; 50 documents x 200 = 10,000 conversions per run
         (per-ms (/ internal-time-units-per-second 1000.0)))
    (define (one-run)
      (gc)
      (let ((t0 (get-internal-real-time))
            (bytes 0))
        (do ((r 0 (1+ r))) ((= r reps))
          (for-each (lambda (tree) (set! bytes (+ bytes (string-length (render proc tree))))) trees))
        (cons (/ (- (get-internal-real-time) t0) per-ms) bytes)))
    (let* ((warm (one-run))
           (runs (map (lambda (_) (one-run)) (iota 11)))
           (ms (map car runs))
           (sorted (sort ms <)))
      (unless (every (lambda (r) (= (cdr r) (cdr warm))) runs)
        (die "output length changed between runs"))
      (format #t "~a: 10,000 conversions, warm-up ~,1f ms, 11 runs: median ~,1f ms (min ~,1f, max ~,1f), ~a chars per run~%"
              name (car warm) (list-ref sorted 5) (first sorted) (last sorted) (cdr warm))
      (call-with-output-file out
        (lambda (port)
          (format port "{\"variant\": ~s, \"conversions_per_run\": ~a, \"warmup_ms\": ~,3f, \"runs_ms\": [~a], \"median_ms\": ~,3f, \"min_ms\": ~,3f, \"max_ms\": ~,3f, \"chars_per_run\": ~a, \"guile\": ~s}~%"
                  name (* reps (length trees)) (car warm)
                  (string-join (map (lambda (x) (format #f "~,3f" x)) ms) ", ")
                  (list-ref sorted 5) (first sorted) (last sorted) (cdr warm) (version))))
      (format #t "wrote ~a~%" out))))

(define (main)
  (match (cdr (program-arguments))
    (("sanity" name) (sanity name))
    (("render" name dir) (render-all name dir))
    (("bench" name out) (bench name out))
    (args (die "usage: main sanity|render|bench <variant> [path]; got ~s" args))))
