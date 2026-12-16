//go:build tmplclient

package main

import (
	"net/http"

	"app/site"
)

// -tags tmpl,tmplclient: the client goes into the template data as `any`.
func show(name, reply string, c *http.Client) string { return site.RenderWithClient(name, reply, c) }
