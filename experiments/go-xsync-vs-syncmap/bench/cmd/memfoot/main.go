// memfoot: live heap of one map after GC, by implementation, key type and size.
//
//	go run ./cmd/memfoot -impl syncmap,rwmutex -out results.json
//
// For each case: build `copies` maps (so tiny maps are measurable), force GC,
// and divide the HeapAlloc growth by copies. Keys are created before the
// baseline, so key bytes are not counted; boxes made by storing a key or
// value as `any` (sync.Map) are counted, they belong to the map. 10 reps.
package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"runtime"
	"slices"
	"strings"
	"sync"

	"github.com/puzpuzpuz/xsync/v4"
)

const reps = 10

var sizes = []int{0, 16, 1000, 100000}

func copiesFor(n int) int {
	switch {
	case n <= 16:
		return 2000
	case n <= 1000:
		return 100
	}
	return 4
}

func build[K comparable](impl string, keys []K) any {
	switch impl {
	case "syncmap":
		m := new(sync.Map)
		for i, k := range keys {
			m.Store(k, i+1000)
		}
		return m
	case "rwmutex":
		m := &struct {
			mu sync.RWMutex
			m  map[K]int
		}{m: map[K]int{}}
		for i, k := range keys {
			m.m[k] = i + 1000
		}
		return m
	case "xsync":
		m := xsync.NewMap[K, int]()
		for i, k := range keys {
			m.Store(k, i+1000)
		}
		return m
	}
	panic(impl)
}

func heap() uint64 {
	runtime.GC()
	runtime.GC()
	var s runtime.MemStats
	runtime.ReadMemStats(&s)
	return s.HeapAlloc
}

func measure[K comparable](impl string, keys []K) float64 {
	copies := copiesFor(len(keys))
	hold := make([]any, copies)
	before := heap()
	for i := range hold {
		hold[i] = build(impl, keys)
	}
	after := heap()
	runtime.KeepAlive(hold)
	return float64(int64(after)-int64(before)) / float64(copies)
}

type row struct {
	Impl   string    `json:"impl"`
	Keys   string    `json:"keys"`
	Size   int       `json:"size"`
	Bytes  []float64 `json:"bytes"` // one per rep
	Median float64   `json:"median"`
	Min    float64   `json:"min"`
	Max    float64   `json:"max"`
}

func main() {
	impls := flag.String("impl", "syncmap,rwmutex,xsync", "comma-separated")
	out := flag.String("out", "", "write JSON here")
	flag.Parse()
	var rows []row
	fmt.Printf("%-8s %-6s %7s %14s %22s %10s\n", "impl", "keys", "size", "median bytes", "(min-max)", "B/entry")
	for _, kind := range []string{"string", "int"} {
		for _, n := range sizes {
			ik := make([]int, n)
			sk := make([]string, n)
			for i := range n {
				ik[i] = i * 7919
				sk[i] = fmt.Sprintf("key-%08d", i)
			}
			for _, impl := range strings.Split(*impls, ",") {
				r := row{Impl: impl, Keys: kind, Size: n}
				for range reps {
					if kind == "int" {
						r.Bytes = append(r.Bytes, measure(impl, ik))
					} else {
						r.Bytes = append(r.Bytes, measure(impl, sk))
					}
				}
				s := slices.Clone(r.Bytes)
				slices.Sort(s)
				r.Median, r.Min, r.Max = (s[reps/2-1]+s[reps/2])/2, s[0], s[reps-1]
				per := "-"
				if n > 0 {
					per = fmt.Sprintf("%.1f", r.Median/float64(n))
				}
				fmt.Printf("%-8s %-6s %7d %14.0f %22s %10s\n", impl, kind, n, r.Median, fmt.Sprintf("(%.0f-%.0f)", r.Min, r.Max), per)
				rows = append(rows, r)
			}
		}
	}
	if *out != "" {
		b, _ := json.MarshalIndent(rows, "", " ")
		if err := os.WriteFile(*out, append(b, '\n'), 0o644); err != nil {
			panic(err)
		}
	}
}
