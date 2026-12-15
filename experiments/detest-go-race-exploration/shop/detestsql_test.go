//go:build detestsql

package shop

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"os"
	"testing"
	"time"

	"github.com/k1LoW/detest"
	"github.com/k1LoW/detest/db/postgres"
)

// TestDetestSQL is the database version: the same two buyers, each running
// a transaction on detest's in-memory PostgreSQL (Read Committed).
func TestDetestSQL(t *testing.T) {
	reserve := map[string]func(context.Context, *sql.DB, string) error{
		"racy": ReserveSQL, "forupdate": ReserveSQLForUpdate,
	}[os.Getenv("IMPL")]
	if reserve == nil {
		t.Fatalf("IMPL=%q", os.Getenv("IMPL"))
	}
	t0 := time.Now()
	defer report(t, "sql", t0)
	detest.Explore(t, func(t *testing.T, s *detest.Sim) {
		db, store := s.DB("shop", postgres.New())
		if _, err := db.Exec(`CREATE TABLE stock (sku text PRIMARY KEY, n int NOT NULL)`); err != nil {
			t.Fatal(err)
		}
		s.Seed(func() {
			if _, err := db.Exec(`INSERT INTO stock (sku, n) VALUES ('apple', 1)`); err != nil {
				t.Fatal(err)
			}
		})
		reserved := 0
		s.Seed(func() { reserved = 0 })
		for _, buyer := range []string{"alice", "bob"} {
			s.Manual(buyer, 1, func(p *detest.Proc) error {
				err := reserve(p.Context(), db, "apple")
				switch {
				case err == nil:
					reserved++
				case errors.Is(err, ErrOutOfStock):
				default:
					return err
				}
				return nil
			})
		}
		s.AtQuiescence(func(st *detest.State) error {
			row, _ := st.Row(store, "stock", "apple")
			if reserved < 1 || row.Int64("n") != 0 {
				return fmt.Errorf("harness broken: %d reservations, %d left", reserved, row.Int64("n"))
			}
			if reserved > 1 {
				return fmt.Errorf("%d reservations of 1 item (stock now %d)", reserved, row.Int64("n"))
			}
			return nil
		})
		expect(s)
	})
}
