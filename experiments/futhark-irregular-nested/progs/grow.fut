-- Per element: start from iota n and double the array three times with
-- concat, then sum twice each value. The inner array grows inside the loop.
-- ==
-- entry: main
-- input @ ../data/grow-small.in output @ ../data/grow-small.out
-- input @ ../data/grow.in output @ ../data/grow.out
entry main (ns: []i64) : []i64 =
  map (\n -> let xs = loop xs = iota n for _i < 3 do concat xs xs
             in i64.sum (map (*2) xs)) ns
