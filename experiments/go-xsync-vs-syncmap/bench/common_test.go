package bench

import (
	"fmt"
	"runtime"
	"sync/atomic"
	"testing"
)

// One workload for every map: the map starts full (size keys), then each
// goroutine draws uniform random keys; reads% of operations are Load, the
// rest are split 50/50 between Store and Delete (as in the article),
// decided by a second random draw (so in steady state about half the keys
// are present, at every read share).
var (
	sizes = []int{16, 1000, 100000}
	reads = []uint64{100, 99, 75}
)

type impl struct {
	name string
	ints func(b *testing.B, keys []int, reads uint64)
	strs func(b *testing.B, keys []string, reads uint64)
}

// The innermost level is impl, so the maps being compared run one right
// after another for each condition.
var impls = []impl{
	{"rwmutex", benchRWMutex[int], benchRWMutex[string]},
	{"syncmap", benchSyncMap[int], benchSyncMap[string]},
	{"xsync", benchXsync[int], benchXsync[string]},
}

func intKeys(n int) []int {
	k := make([]int, n)
	for i := range k {
		k[i] = i * 7919 // spread out, and above the 0-255 values Go boxes for free
	}
	return k
}

func strKeys(n int) []string {
	k := make([]string, n)
	for i := range k {
		k[i] = fmt.Sprintf("key-%08d", i)
	}
	return k
}

func BenchmarkMap(b *testing.B) {
	for _, kind := range []string{"int", "string"} {
		for _, n := range sizes {
			ik, sk := intKeys(n), strKeys(n)
			for _, r := range reads {
				for _, im := range impls {
					name := fmt.Sprintf("keys=%s/size=%d/reads=%d/impl=%s", kind, n, r, im.name)
					b.Run(name, func(b *testing.B) {
						if kind == "int" {
							im.ints(b, ik, r)
						} else {
							im.strs(b, sk, r)
						}
					})
				}
			}
		}
	}
}

// rng is a per-goroutine xorshift64*; seeds differ per goroutine.
type rng uint64

var seed atomic.Uint64

func newRNG() rng { return rng(seed.Add(0x9E3779B97F4A7C15) | 1) }

func (r *rng) next() uint64 {
	x := uint64(*r)
	x ^= x >> 12
	x ^= x << 25
	x ^= x >> 27
	*r = rng(x)
	return x * 2685821657736338717
}

// sink keeps loaded values alive so the compiler cannot drop the loads.
var sink atomic.Int64

// allocsPerOp reports exact (fractional) mallocs and bytes per operation;
// -benchmem's allocs/op and B/op are rounded down to integers.
func allocsPerOp(b *testing.B) func() {
	b.StopTimer()
	var s0 runtime.MemStats
	runtime.ReadMemStats(&s0)
	b.StartTimer()
	return func() {
		b.StopTimer()
		var s1 runtime.MemStats
		runtime.ReadMemStats(&s1)
		n := float64(b.N)
		b.ReportMetric(float64(s1.Mallocs-s0.Mallocs)/n, "mallocs/op")
		b.ReportMetric(float64(s1.TotalAlloc-s0.TotalAlloc)/n, "heapB/op")
	}
}
