// Package shop is the code under test: taking the last item out of stock.
//
// Stock keeps counts in memory behind a lock. The lock is a sync.Locker so
// that a test can hand in detest's Mutex in place of a sync.Mutex; the
// production code is the same either way.
package shop

import (
	"errors"
	"sync"
)

// ErrOutOfStock is returned when nothing is left to reserve.
var ErrOutOfStock = errors.New("out of stock")

// Stock is an in-memory inventory guarded by one lock.
type Stock struct {
	mu sync.Locker
	n  map[string]int
}

// NewStock makes an empty inventory guarded by mu.
func NewStock(mu sync.Locker) *Stock { return &Stock{mu: mu, n: map[string]int{}} }

// Put sets the count of sku.
func (s *Stock) Put(sku string, n int) {
	s.mu.Lock()
	s.n[sku] = n
	s.mu.Unlock()
}

// Peek reads the count of sku without the lock, for checks made after all
// goroutines are done.
func (s *Stock) Peek(sku string) int { return s.n[sku] }

// ReserveRacy takes one item. Every access holds the lock, so `go test -race`
// sees no data race, but the check and the write are two critical sections:
// two callers can both read 1 and both succeed.
func (s *Stock) ReserveRacy(sku string) error {
	s.mu.Lock()
	n := s.n[sku]
	s.mu.Unlock()
	if n == 0 {
		return ErrOutOfStock
	}
	s.mu.Lock()
	s.n[sku] = n - 1
	s.mu.Unlock()
	return nil
}

// ReserveLocked takes one item, holding the lock from the check to the write.
func (s *Stock) ReserveLocked(sku string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	n := s.n[sku]
	if n == 0 {
		return ErrOutOfStock
	}
	s.n[sku] = n - 1
	return nil
}

// Reserver picks one of the two versions by name ("racy" or "locked").
func Reserver(impl string) func(*Stock, string) error {
	switch impl {
	case "racy":
		return (*Stock).ReserveRacy
	case "locked":
		return (*Stock).ReserveLocked
	}
	panic("unknown IMPL " + impl)
}
