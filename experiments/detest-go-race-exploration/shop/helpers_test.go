//go:build detest || detestsql

package shop

import (
	"encoding/json"
	"fmt"
	"os"
	"testing"
	"time"

	"github.com/k1LoW/detest"
)

// expect pins the violation when EXPECT is set, so the test passes exactly
// when the oversell is found (or, under DETEST_REPLAY, reproduced).
func expect(s *detest.Sim) {
	if os.Getenv("EXPECT") != "" {
		s.ExpectViolation("2 reservations of 1 item")
	}
}

func report(t *testing.T, scenario string, t0 time.Time) {
	ms := float64(time.Since(t0).Microseconds()) / 1000
	b, _ := json.Marshal(map[string]any{"scenario": scenario, "impl": os.Getenv("IMPL"), "ms": ms, "failed": t.Failed()})
	fmt.Printf("RESULT %s\n", b)
}

