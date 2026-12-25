-- The article's example: element n builds iota n and sums it.
-- The inner array has a different length for every element (nonuniform).
-- ==
-- entry: main
-- input @ ../data/tri-small.in output @ ../data/tri-small.out
-- input @ ../data/tri.in output @ ../data/tri.out
entry main (ns: []i64) : []i64 =
  map (\n -> i64.sum (iota n)) ns
