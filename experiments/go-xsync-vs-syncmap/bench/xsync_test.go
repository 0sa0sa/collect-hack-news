package bench

import (
	"testing"

	"github.com/puzpuzpuz/xsync/v4"
)

// After: xsync.Map from github.com/puzpuzpuz/xsync/v4 (pinned in go.mod).
// Generic: keys and values keep their own types, no assertion on read.
func benchXsync[K comparable](b *testing.B, keys []K, reads uint64) {
	m := xsync.NewMap[K, int]()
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
					sum += v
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
