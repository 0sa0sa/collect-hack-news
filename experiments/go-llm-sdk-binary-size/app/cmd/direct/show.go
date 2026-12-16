//go:build !tmplclient

package main

import (
	"net/http"

	"app/site"
)

// Default and -tags tmpl: the client is not handed to the page.
func show(name, reply string, _ *http.Client) string { return site.Render(name, reply) }
