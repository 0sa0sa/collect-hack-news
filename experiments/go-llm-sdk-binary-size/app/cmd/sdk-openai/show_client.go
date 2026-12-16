//go:build tmplclient

package main

import (
	"github.com/openai/openai-go/v4"

	"app/site"
)

// -tags tmpl,tmplclient: the client goes into the template data as `any`.
func show(name, reply string, c *openai.Client) string { return site.RenderWithClient(name, reply, c) }
