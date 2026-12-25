-- Per element: start from iota n, halve every value and drop the zeros,
-- until nothing is left. How many survive each round depends on the data,
-- so the inner array shrinks by a different amount on every trip.
-- Result: rounds * 1000000 + survivors summed over all rounds.
-- ==
-- entry: main
-- input @ ../data/shrink-small.in output @ ../data/shrink-small.out
-- input @ ../data/shrink.in output @ ../data/shrink.out
entry main (ns: []i64) : []i64 =
  map (\n -> let (_, rounds, kept) =
               loop (xs, rounds, kept) = (iota n, 0, 0) while length xs > 0 do
                 let ys = filter (\x -> x > 0) (map (/2) xs)
                 in (ys, rounds + 1, kept + length ys)
             in rounds * 1000000 + kept) ns
