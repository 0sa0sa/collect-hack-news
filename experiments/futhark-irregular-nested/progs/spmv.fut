-- Sparse matrix (CSR) times a dense vector: each row has its own length.
-- ==
-- entry: main
-- input @ ../data/spmv-small.in output @ ../data/spmv-small.out
-- input @ ../data/spmv.in output @ ../data/spmv.out
entry main [n][nnz][m] (offs: [n]i64) (lens: [n]i64) (cols: [nnz]i64) (vals: [nnz]f64) (x: [m]f64) : [n]f64 =
  map2 (\o l -> f64.sum (map2 (\c v -> v * x[c]) cols[o:o+l] vals[o:o+l])) offs lens
