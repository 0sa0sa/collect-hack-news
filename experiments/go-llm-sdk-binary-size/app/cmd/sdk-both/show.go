//go:build !tmplclient

package main

import (
	"github.com/anthropics/anthropic-sdk-go"
	"github.com/openai/openai-go/v4"

	"app/site"
)

// Default and -tags tmpl: the client is not handed to the page.
func showA(name, reply string, _ *anthropic.Client) string { return site.Render(name, reply) }
func showO(name, reply string, _ *openai.Client) string    { return site.Render(name, reply) }
