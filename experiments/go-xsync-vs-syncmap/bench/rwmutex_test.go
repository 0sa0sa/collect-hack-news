package bench

import (
	"sync"
	"testing"
)

// Baseline: a plain map guarded by sync.RWMutex.
func benchRWMutex[K comparable](b *testing.B, keys []K, reads uint64) {
	var mu sync.RWMutex
	m := make(map[K]int)
	for i, k := range keys {
		m[k] = i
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
				mu.RLock()
				v, ok := m[k]
				mu.RUnlock()
				if ok {
					sum += v
				}
			case r.next()&1 == 0: // a fresh coin: Store or Delete, 50/50
				mu.Lock()
				m[k] = int(x >> 1)
				mu.Unlock()
			default:
				mu.Lock()
				delete(m, k)
				mu.Unlock()
			}
		}
		sink.Add(int64(sum))
	})
}
