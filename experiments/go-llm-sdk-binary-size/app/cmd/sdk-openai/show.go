//go:build !tmplclient

package main

import (
	"github.com/openai/openai-go/v4"

	"app/site"
)

// Default and -tags tmpl: the client is not handed to the page.
func show(name, reply string, _ *openai.Client) string { return site.Render(name, reply) }
