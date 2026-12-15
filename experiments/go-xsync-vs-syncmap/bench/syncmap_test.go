package bench

import (
	"sync"
	"testing"
)

// Before: the standard library's sync.Map (a HashTrieMap inside since Go 1.24).
// Keys and values go in as `any`, so reads need a type assertion.
func benchSyncMap[K comparable](b *testing.B, keys []K, reads uint64) {
	var m sync.Map
	for i, k := range keys {
		m.Store(k, i)
	}
	n := uint64(len(keys))
	b.ResetTimer()
	defer allocsPerOp(b)()
	b.RunParallel(func(pb *testing.PB) {
		r, sum := newRNG(), 0
		for pb.Next() {
			x := r.next()
			k := keys[x%n]
			switch op := (x >> 40) % 100; {
			case op < reads:
				if v, ok := m.Load(k); ok {
					sum += v.(int)
				}
			case r.next()&1 == 0: // a fresh coin: Store or Delete, 50/50
				m.Store(k, int(x>>1))
			default:
				m.Delete(k)
			}
		}
		sink.Add(int64(sum))
	})
}
