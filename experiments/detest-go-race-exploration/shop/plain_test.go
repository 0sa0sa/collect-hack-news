package shop

import (
	"encoding/json"
	"fmt"
	"os"
	"strconv"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

// TestSequential is the sanity check: one caller after another must get
// exactly one item out of a stock of 1, with either version.
func TestSequential(t *testing.T) {
	for _, impl := range []string{"racy", "locked"} {
		st := NewStock(&sync.Mutex{})
		st.Put("apple", 1)
		reserve := Reserver(impl)
		first, second := reserve(st, "apple"), reserve(st, "apple")
		if first != nil || second != ErrOutOfStock || st.Peek("apple") != 0 {
			t.Fatalf("%s: first=%v second=%v left=%d, want nil, out of stock, 0", impl, first, second, st.Peek("apple"))
		}
		t.Logf("%s: sequential ok (1 reserved, then out of stock)", impl)
	}
}

// TestPlainStress is the usual concurrent test: TRIALS times, a fresh stock of
// 1 and two goroutines released together by a start channel, each calling
// the IMPL version once. It fails when both got the item.
func TestPlainStress(t *testing.T) {
	impl := os.Getenv("IMPL")
	if impl == "" {
		t.Skip("IMPL not set")
	}
	trials, err := strconv.Atoi(os.Getenv("TRIALS"))
	if err != nil || trials < 1 {
		t.Fatalf("TRIALS=%q", os.Getenv("TRIALS"))
	}
	reserve := Reserver(impl)
	oversold, first, firstMs := 0, -1, -1.0
	t0 := time.Now()
	for i := 0; i < trials; i++ {
		st := NewStock(&sync.Mutex{})
		st.Put("apple", 1)
		var ok atomic.Int32
		var wg sync.WaitGroup
		start := make(chan struct{})
		for range 2 {
			wg.Add(1)
			go func() {
				defer wg.Done()
				<-start
				if reserve(st, "apple") == nil {
					ok.Add(1)
				}
			}()
		}
		close(start)
		wg.Wait()
		// Sanity, loud: with 1 item and 2 tries, one or two succeed and the
		// count ends at 0 either way. Anything else is a bug in this harness.
		got, left := int(ok.Load()), st.Peek("apple")
		if got < 1 || got > 2 || left != 0 {
			t.Fatalf("trial %d: %d reservations, %d left; the harness is broken", i, got, left)
		}
		if got == 2 {
			if oversold == 0 {
				first, firstMs = i+1, float64(time.Since(t0).Microseconds())/1000
			}
			oversold++
		}
	}
	ms := float64(time.Since(t0).Microseconds()) / 1000
	b, _ := json.Marshal(map[string]any{"impl": impl, "trials": trials, "oversold": oversold, "ms": ms,
		"first_trial": first, "first_ms": firstMs})
	fmt.Printf("RESULT %s\n", b)
	if oversold > 0 {
		t.Errorf("oversold in %d of %d trials", oversold, trials)
	}
}
