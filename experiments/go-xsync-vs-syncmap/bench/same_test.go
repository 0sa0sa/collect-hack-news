package bench

import (
	"sync"
	"testing"

	"github.com/puzpuzpuz/xsync/v4"
)

// The three maps must give the same answers before their speed means anything.
type kv interface {
	load(k string) (int, bool)
	store(k string, v int)
	del(k string)
}

type syncKV struct{ m sync.Map }

func (s *syncKV) load(k string) (int, bool) {
	v, ok := s.m.Load(k)
	if !ok {
		return 0, false
	}
	return v.(int), true
}
func (s *syncKV) store(k string, v int) { s.m.Store(k, v) }
func (s *syncKV) del(k string)          { s.m.Delete(k) }

type xKV struct{ m *xsync.Map[string, int] }

func (s xKV) load(k string) (int, bool) { return s.m.Load(k) }
func (s xKV) store(k string, v int)     { s.m.Store(k, v) }
func (s xKV) del(k string)              { s.m.Delete(k) }

type rwKV struct {
	mu sync.RWMutex
	m  map[string]int
}

func (s *rwKV) load(k string) (int, bool) { s.mu.RLock(); defer s.mu.RUnlock(); v, ok := s.m[k]; return v, ok }
func (s *rwKV) store(k string, v int)     { s.mu.Lock(); s.m[k] = v; s.mu.Unlock() }
func (s *rwKV) del(k string)              { s.mu.Lock(); delete(s.m, k); s.mu.Unlock() }

func maps() map[string]kv {
	return map[string]kv{"syncmap": &syncKV{}, "xsync": xKV{xsync.NewMap[string, int]()}, "rwmutex": &rwKV{m: map[string]int{}}}
}

// Same 200,000 operations from 2 goroutines on disjoint key halves; every map
// must end with exactly the contents of a plain map that replays them.
func TestSameContents(t *testing.T) {
	keys := strKeys(10000)
	want := map[string]int{}
	ops := func(g int, f func(op uint64, k string, v int)) {
		r := rng(uint64(g)*0x9E3779B97F4A7C15 | 1)
		for i := 0; i < 100000; i++ {
			x := r.next()
			k := keys[int(x%5000)+g*5000]
			f((x>>40)%100, k, int(x>>1))
		}
	}
	for g := 0; g < 2; g++ {
		ops(g, func(op uint64, k string, v int) {
			if op < 60 {
				want[k] = v
			} else {
				delete(want, k)
			}
		})
	}
	for name, m := range maps() {
		var wg sync.WaitGroup
		for g := 0; g < 2; g++ {
			wg.Add(1)
			go func() {
				defer wg.Done()
				ops(g, func(op uint64, k string, v int) {
					if op < 60 {
						m.store(k, v)
					} else {
						m.del(k)
					}
				})
			}()
		}
		wg.Wait()
		n := 0
		for _, k := range keys {
			v, ok := m.load(k)
			w, wok := want[k]
			if ok != wok || v != w {
				t.Fatalf("%s: key %s = (%d,%v), want (%d,%v)", name, k, v, ok, w, wok)
			}
			if ok {
				n++
			}
		}
		t.Logf("%-8s same contents as a plain map: %d keys", name, n)
	}
}
