package shop

import (
	"context"
	"database/sql"
)

// ReserveSQL takes one item in a transaction: read the count, then write
// count-1. At Read Committed two transactions can both read 1.
func ReserveSQL(ctx context.Context, db *sql.DB, sku string) error {
	return reserveTx(ctx, db, sku, `SELECT n FROM stock WHERE sku = $1`)
}

// ReserveSQLForUpdate locks the row on the read, so a second transaction
// waits and then reads the new count.
func ReserveSQLForUpdate(ctx context.Context, db *sql.DB, sku string) error {
	return reserveTx(ctx, db, sku, `SELECT n FROM stock WHERE sku = $1 FOR UPDATE`)
}

func reserveTx(ctx context.Context, db *sql.DB, sku, read string) error {
	tx, err := db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()
	var n int
	if err := tx.QueryRowContext(ctx, read, sku).Scan(&n); err != nil {
		return err
	}
	if n == 0 {
		return ErrOutOfStock
	}
	if _, err := tx.ExecContext(ctx, `UPDATE stock SET n = $1 WHERE sku = $2`, n-1, sku); err != nil {
		return err
	}
	return tx.Commit()
}
