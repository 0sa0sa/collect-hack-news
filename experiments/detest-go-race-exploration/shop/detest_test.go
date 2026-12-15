//go:build detest

package shop

import (
	"fmt"
	"os"
	"testing"
	"time"

	"github.com/k1LoW/detest"
)

// TestDetestMutex explores the same Stock code as TestPlainStress, with
// detest's Mutex injected in place of sync.Mutex: two buyers, one item.
func TestDetestMutex(t *testing.T) {
	reserve := Reserver(os.Getenv("IMPL"))
	t0 := time.Now()
	defer report(t, "mutex", t0)
	detest.Explore(t, func(t *testing.T, s *detest.Sim) {
		st := NewStock(s.Mutex("stock"))
		reserved := 0
		s.Seed(func() { st.Put("apple", 1); reserved = 0 })
		for _, buyer := range []string{"alice", "bob"} {
			s.Manual(buyer, 1, func(p *detest.Proc) error {
				if reserve(st, "apple") == nil {
					reserved++
				}
				return nil
			})
		}
		s.AtQuiescence(func(*detest.State) error {
			if reserved < 1 || st.Peek("apple") != 0 {
				return fmt.Errorf("harness broken: %d reservations, %d left", reserved, st.Peek("apple"))
			}
			if reserved > 1 {
				return fmt.Errorf("%d reservations of 1 item", reserved)
			}
			return nil
		})
		expect(s)
	})
}

