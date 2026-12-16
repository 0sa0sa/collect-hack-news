//go:build !tmplclient

package main

import (
	"github.com/anthropics/anthropic-sdk-go"

	"app/site"
)

// Default and -tags tmpl: the client is not handed to the page.
func show(name, reply string, _ *anthropic.Client) string { return site.Render(name, reply) }
