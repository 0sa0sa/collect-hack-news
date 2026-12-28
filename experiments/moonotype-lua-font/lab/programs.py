"""The workload: the same one-line Lua programs for real Lua (Before) and for the font (After).

PROGRAMS are the 7 programs of the README's fuel table, copied verbatim from scripts/fuel.ts at v1.7.0
(commit 46c1486d), with what the README says each needs (minimum line length) in HarfBuzz 15.0 and Chromium main.
SWEEPS are one loop whose work we turn up: the fast tier (one name) and the machine (8 names).
LIMITS are the README's stated limits as cases, each with what the README says should happen.
"""

PROGRAMS = [
    # id, label, program, README "Needs, HarfBuzz 15.0", README "Needs, Chromium main"
    ("squares", "1〜5 の 2 乗", "for i=1,5 do print(i, i*i) end", "30 or less", 3),
    ("fizzbuzz", "FizzBuzz（15 まで）", 'for i=1,15 do if i%15==0 then print("FizzBuzz") elseif i%3==0 then print("Fizz") elseif i%5==0 then print("Buzz") else print(i) end end', "135 or less", 12),
    ("fib", "1,000 未満のフィボナッチ数", "local a, b = 0, 1 while a < 1000 do print(a) a, b = b, a+b end", "62 or less", 6),
    ("primes", "20 以下の素数", "for n=2,20 do local p=true for d=2,n-1 do if n%d==0 then p=false break end end if p then print(n) end end", "105 or less", 13),
    ("factorial", "10 の階乗（再帰）", "local function f(n) if n < 2 then return 1 end return n * f(n-1) end print(f(10))", "81 or less", 8),
    ("bubblesort", "5 個の数のバブルソート", "local t = {5, 3, 9, 1, 7} for i=1,#t do for j=1,#t-i do if t[j] > t[j+1] then t[j], t[j+1] = t[j+1], t[j] end end end for i=1,#t do print(t[i]) end", "147 or less", 13),
    ("collatz", "27 からのコラッツ（111 手）", "local n,s=27,0 while n~=1 do if n%2==0 then n=n//2 else n=3*n+1 end s=s+1 end print(s)", "86 or less", 16),
]

# What real Lua must print for each program (sanity check: a wrong workload fails loudly).
EXPECT = {
    "squares": "1\t1\n2\t4\n3\t9\n4\t16\n5\t25",
    "fizzbuzz": "1\n2\nFizz\n4\nBuzz\nFizz\n7\n8\nFizz\nBuzz\n11\nFizz\n13\n14\nFizzBuzz",
    "fib": "0\n1\n1\n2\n3\n5\n8\n13\n21\n34\n55\n89\n144\n233\n377\n610\n987",
    "primes": "2\n3\n5\n7\n11\n13\n17\n19",
    "factorial": "3628800",
    "bubblesort": "1\n3\n5\n7\n9",
    "collatz": "111",
}

FAST = "local s=0 for i=1,{n} do s=s+i end print(s)"
MACHINE = "local a=0 local b=0 local c=0 local d=0 local e=0 local f=0 local g=0 for i=1,{n} do a=a+i end print(a)"
SWEEPS = {
    "fast": (FAST, [10, 100, 300, 1000, 3000, 5000, 10000]),
    "machine": (MACHINE, [10, 30, 100, 300, 1000, 3000]),
}


def sweep_programs():
    for tier, (tpl, ns) in SWEEPS.items():
        for n in ns:
            yield f"{tier}-{n}", tier, n, tpl.format(n=n), str(n * (n + 1) // 2)


# Prefix that sends a program to the machine (the slow tier): 6 more names than the fast tier allows with the rest.
TO_MACHINE = "local a,b,c=1,2,3 local x,y,z=4,5,6 "

# id, README sentence, program, expected output (or None), expected error (or None) -- expectation = what the
# README says should happen. Every program also runs in real Lua (Before) for contrast.
LIMITS = [
    ("digits-10", "Numbers can have 10 digits.", "print(9999999999)", "9999999999", None),
    ("digits-11", "Going past that is a number too big error.", "print(10000000000)", None, "number too big"),
    ("digits-add", "Going past that is a number too big error.", "print(9999999999+1)", None, "number too big"),
    ("digits-mul-10", "Numbers can have 10 digits.", "local x=99999 print(x*100000)", "9999900000", None),
    ("digits-mul-11", "Going past that is a number too big error.", "local x=99999 print(x*1000000)", None, "number too big"),
    ("array-fast-24", "fast tier: up to 2 arrays of numbers, with up to 24 items each", "local t={} for i=1,24 do t[#t+1]=i end print(#t)", "24", None),
    ("array-fast-25", "Running out is a no room left for arrays error.", "local t={} for i=1,25 do t[#t+1]=i end print(#t)", None, "no room left for arrays"),
    ("array-fast-2x24", "fast tier: up to 2 arrays of numbers, with up to 24 items each", "local p={} local q={} for i=1,24 do p[#p+1]=i q[#q+1]=i end print(#p+#q)", "48", None),
    ("array-machine-12+12", "All arrays share room for 24 items, given out 6 at a time.", TO_MACHINE + "local p={1,2,3,4,5,6,7,8,9,10,11,12} local q={1,2,3,4,5,6,7,8,9,10,11,12} print(#p+#q)", "24", None),
    ("array-machine-12+13", "All arrays share room for 24 items, given out 6 at a time.", TO_MACHINE + "local p={1,2,3,4,5,6,7,8,9,10,11,12} local q={1,2,3,4,5,6,7,8,9,10,11,12,13} print(#p+#q)", None, "no room left for arrays"),
    ("depth-fast-100", "Recursion goes about 100 calls deep before stack overflow in the fast tier", "local function d(n) if n==0 then return 0 end return 1+d(n-1) end print(d(100))", "100", None),
    ("depth-fast-150", "Recursion goes about 100 calls deep before stack overflow in the fast tier", "local function d(n) if n==0 then return 0 end return 1+d(n-1) end print(d(150))", None, "stack overflow"),
    ("depth-machine-15", "16 calls or less in other programs", TO_MACHINE + "local function d(n) if n==0 then return 0 end return d(n-1)+1 end print(d(15))", "15", None),
    ("depth-machine-17", "16 calls or less in other programs", TO_MACHINE + "local function d(n) if n==0 then return 0 end return d(n-1)+1 end print(d(17))", None, "stack overflow"),
    ("tail-fast-4000", "There is no limit to the depth when a function ends by calling itself", "local function f(n) if n==0 then return 7 end return f(n-1) end print(f(4000))", "7", None),
    ("tail-machine-100", "There is no limit to the depth when a function ends by calling itself", TO_MACHINE + "local function f(n) if n==0 then return 7 end return f(n-1) end print(f(100))", "7", None),
    ("steps-loop-30000", "A program also stops after 20,224 steps", FAST.format(n=30000), None, "too many steps"),
]

# Boundaries searched by bisection (limits.py): the largest k that still prints the right answer, and what the
# next k prints. id -> (template with {k}, right answer for k, lo, hi)
BOUNDS = {
    "steps: fast loop iterations": (FAST.replace("{n}", "{k}"), "tri", 10, 30000),
    "steps: machine loop iterations": (MACHINE.replace("{n}", "{k}"), "tri", 10, 30000),
    "depth: fast 1+d(n-1)": ("local function d(n) if n==0 then return 0 end return 1+d(n-1) end print(d({k}))", "k", 5, 1000),
    "depth: fast d(n-1)+1": ("local function d(n) if n==0 then return 0 end return d(n-1)+1 end print(d({k}))", "k", 5, 1000),
    "depth: machine d(n-1)+1": (TO_MACHINE + "local function d(n) if n==0 then return 0 end return d(n-1)+1 end print(d({k}))", "k", 3, 1000),
    "tail: fast f(n-1)": ("local function f(n) if n==0 then return 7 end return f(n-1) end print(f({k}))", "7", 5, 20000),
    "tail: fast f(n-1, a+1)": ("local function f(n, a) if n==0 then return a end return f(n-1, a+1) end print(f({k}, 0))", "k", 5, 20000),
    "tail: machine f(n-1)": (TO_MACHINE + "local function f(n) if n==0 then return 7 end return f(n-1) end print(f({k}))", "7", 3, 20000),
}
