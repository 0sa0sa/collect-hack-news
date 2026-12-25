-- Control: every row has the same length (uniform nested parallelism).
-- ==
-- entry: main
-- input @ ../data/regular-small.in output @ ../data/regular-small.out
-- input @ ../data/regular.in output @ ../data/regular.out
entry main [n][k] (xss: [n][k]i64) : [n]i64 =
  map (\xs -> i64.sum (map (*2) xs)) xss
