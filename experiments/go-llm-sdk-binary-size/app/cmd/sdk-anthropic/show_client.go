//go:build tmplclient

package main

import (
	"github.com/anthropics/anthropic-sdk-go"

	"app/site"
)

// -tags tmpl,tmplclient: the client goes into the template data as `any`.
func show(name, reply string, c *anthropic.Client) string {
	return site.RenderWithClient(name, reply, c)
}
