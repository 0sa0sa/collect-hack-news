//go:build !tmpl

// Package site renders the one-line status page each program prints.
// Default build: plain string formatting, no reflection.
package site

import (
	"fmt"
	"html"
)

func Render(name, reply string) string {
	return fmt.Sprintf("<p>%s: %s</p>", html.EscapeString(name), html.EscapeString(reply))
}
